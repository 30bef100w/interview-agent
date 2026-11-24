import json
import threading
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import interview, meta, resume
from app.api.deps import get_current_user
from app.db import Base, get_db
from app.models import InterviewSession, Resume, User
from app.schemas.interview import InterviewState


@pytest.fixture
def lifecycle(tmp_path, monkeypatch):
    engine = create_engine('sqlite://', connect_args={'check_same_thread': False},poolclass=StaticPool)
    @event.listens_for(engine, 'connect')
    def foreign_keys(conn, record):
        conn.execute('PRAGMA foreign_keys=ON')
    Base.metadata.create_all(engine)
    factory = sessionmaker(engine)
    uploads = tmp_path / 'uploads'
    uploads.mkdir()
    monkeypatch.setattr(resume, 'UPLOAD_DIR', uploads)
    with factory() as db:
        user = User(username='test',password_hash='test',platform_quota=3)
        other = User(username='other',password_hash='test')
        db.add_all([user,other]); db.flush()
        old = Resume(user_id=user.id,filename='old.pdf',raw_text='old',stored_path='old.pdf')
        fresh = Resume(user_id=user.id,filename='new.pdf',raw_text='new',stored_path='new.pdf')
        foreign = Resume(user_id=other.id,filename='other.pdf',raw_text='other')
        db.add_all([old,fresh,foreign]); db.flush()
        session = InterviewSession(user_id=user.id,resume_id=old.id,status='active',
                                   interview_mode='full',interview_type='full')
        db.add(session); db.flush()
        session.state_json=json.dumps(InterviewState(session.id,'old',{}).to_dict())
        db.commit()
        ids=user.id,old.id,fresh.id,foreign.id,session.id
    for name in ('old.pdf','new.pdf'):
        (uploads/name).write_bytes(b'test')
    app=FastAPI()
    for router in (resume.router,interview.router,meta.router): app.include_router(router)
    def override_db():
        with factory() as db: yield db
    def current():
        with factory() as db: return db.get(User,ids[0])
    app.dependency_overrides[get_db]=override_db
    app.dependency_overrides[get_current_user]=current
    with TestClient(app) as client:
        yield client,factory,ids,uploads
    engine.dispose()


def test_used_resume_can_leave_list_without_losing_interviews(lifecycle):
    client,factory,(uid,old,fresh,foreign,sid),uploads=lifecycle
    assert client.delete(f'/api/resume/{foreign}').status_code==404
    assert client.delete(f'/api/resume/{old}').status_code==204
    assert [r['id'] for r in client.get('/api/resume').json()]==[fresh]
    assert client.get(f'/api/resume/{old}').status_code==404
    assert client.get(f'/api/meta/infer-role?resume_id={old}').status_code==404
    assert client.post('/api/interview/session',json={'resume_id':old,'interview_mode':'full','interview_type':'full'}).status_code==404
    assert client.get(f'/api/interview/session/{sid}').status_code==200
    with factory() as db:
        assert db.get(Resume,old).deleted_at is not None
        assert db.get(InterviewSession,sid).resume_id==old
        assert db.get(User,uid).platform_quota==3
    assert (uploads/'old.pdf').exists()


def test_unused_resume_is_removed_after_commit(lifecycle):
    client,factory,(_,_,fresh,_,_),uploads=lifecycle
    assert client.delete(f'/api/resume/{fresh}').status_code==204
    with factory() as db:
        assert db.get(Resume,fresh) is None
    assert not (uploads/'new.pdf').exists()


def test_graph_progress_replaces_stale_22_percent(monkeypatch):
    trace={'steps':[{'step':'retrieval_role_filter'},
                    {'step':'graph_seed_resolution','progress':26,'label':'解析项目场景与知识点'},
                    {'step':'graph_project_rerank','progress':39,'label':'项目参考题语义排序（2/2）'},
                    {'step':'graph_project_retrieve','progress':35}]}
    monkeypatch.setattr(interview,'_read_create_trace',lambda _:trace)
    assert interview._read_create_progress(1)==(39,'项目参考题语义排序（2/2）','graph_project_rerank')


def test_seed_resolutions_overlap_and_keep_project_order(monkeypatch):
    from app.services.graph_retrieval_runtime import GraphRetrievalRuntime,settings
    from app.services.graph_retrieval import ProjectQuery
    runtime=object.__new__(GraphRetrievalRuntime)
    barrier=threading.Barrier(2,timeout=3)
    def resolve(project,llm,*,project_id,company,focus):
        barrier.wait()
        return SimpleNamespace(query=ProjectQuery(project_id=project_id,project_text=project['name']),
                               scene_evidence=(),concept_evidence=())
    runtime.llm=object()
    runtime.resolver=SimpleNamespace(resolve=resolve)
    runtime.retriever=SimpleNamespace(project_retrieve=lambda *a,**kw:{'candidates':[],'meta':{'trace':[]}})
    runtime.snapshot=SimpleNamespace(name='test.zip')
    runtime.include_drafts=False
    runtime.graph=SimpleNamespace(runtime_manifest={})
    events=[]
    runtime.on_progress=lambda *args:events.append(args)
    result=runtime.retrieve_projects({'projects':[{'name':'first'},{'name':'second'}]})
    assert [p['project_id'] for p in result['projects']]==['p1','p2']
    assert events[0][0]=='graph_seed_resolution'
    assert [e[1] for e in events if e[0]=='graph_project_done']==[0,1]


def test_usage_sink_serializes_parallel_callbacks():
    from app.services.llm.client import UsageSink
    from concurrent.futures import ThreadPoolExecutor
    active=threading.Lock()
    rows=[]
    class DB:
        def add(self,row):
            assert active.acquire(blocking=False)
            try: rows.append(row)
            finally: active.release()
    sink=UsageSink(1,1,DB())
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda _:sink.record('test','model',1,2,.01),range(30)))
    assert len(rows)==30

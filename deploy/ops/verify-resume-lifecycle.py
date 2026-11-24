"""Actual HTTPS upload/delete with temporary PDF files and a test-owned history row."""
import json
import secrets
from pathlib import Path

import httpx
import pymupdf
from sqlalchemy import delete,select

from app.db import SessionLocal
from app.models import InterviewSession,Resume,User
from app.schemas.interview import InterviewState
from app.services.auth_service import hash_password
from app.api.resume import UPLOAD_DIR

uid=sid=None
files=[]
username='_resume_check_'+secrets.token_hex(6)
password=secrets.token_urlsafe(24)
def expect(response,status=200):
    assert response.status_code==status,(response.request.url.path,response.status_code)
    return response.json() if response.content else None
try:
    with SessionLocal() as db:
        u=User(username=username,password_hash=hash_password(password),is_test=1,platform_quota=1)
        db.add(u); db.commit(); uid=u.id
    doc=pymupdf.open()
    page=doc.new_page()
    page.insert_text((72,72),'Temporary resume lifecycle check. Python, Java, Redis. No personal data.')
    pdf=doc.tobytes(); doc.close()
    with httpx.Client(base_url='https://deeplyask.online',timeout=30) as client:
        token=expect(client.post('/api/auth/login',json={'username':username,'password':password}))['access_token']
        client.headers['Authorization']='Bearer '+token
        old=expect(client.post('/api/resume/upload',files={'file':('resume.pdf',pdf,'application/pdf')}),201)['id']
        new=expect(client.post('/api/resume/upload',files={'file':('resume.pdf',pdf,'application/pdf')}),201)['id']
        assert old!=new
        with SessionLocal() as db:
            files=[r.stored_path for r in db.scalars(select(Resume).where(Resume.user_id==uid))]
            assert len(set(files))==2
            s=InterviewSession(user_id=uid,resume_id=old,interview_mode='full',interview_type='full',status='active')
            db.add(s); db.flush(); sid=s.id
            s.state_json=json.dumps(InterviewState(sid,'synthetic',{}).to_dict())
            db.commit()
        expect(client.delete(f'/api/resume/{old}'),204)
        assert [r['id'] for r in expect(client.get('/api/resume'))]==[new]
        expect(client.get(f'/api/resume/{old}'),404)
        expect(client.get(f'/api/interview/session/{sid}'))
        expect(client.post('/api/interview/session',json={'resume_id':old,'interview_mode':'full','interview_type':'full'}),404)
        expect(client.delete(f'/api/resume/{new}'),204)
        with SessionLocal() as db:
            assert db.get(Resume,old).deleted_at is not None
            assert db.get(InterviewSession,sid).resume_id==old
            assert db.get(Resume,new) is None
            assert db.get(User,uid).platform_quota==1
        print('HTTPS_RESUME_UPLOAD_DELETE_PASSED; HISTORY_PRESERVED; ARCHIVED_CREATION_REJECTED; QUOTA_UNCHANGED')
finally:
    if uid is not None:
        with SessionLocal() as db:
            if sid is not None: db.execute(delete(InterviewSession).where(InterviewSession.id==sid,InterviewSession.user_id==uid))
            db.execute(delete(Resume).where(Resume.user_id==uid))
            db.execute(delete(User).where(User.id==uid,User.username==username,User.is_test==1))
            db.commit()
        for name in files: (UPLOAD_DIR/Path(name).name).unlink(missing_ok=True)
        print('TEMPORARY_RESUME_TEST_DATA_REMOVED')

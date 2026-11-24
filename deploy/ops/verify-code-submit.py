"""Live HTTPS run/submit/retry test on an isolated temporary coding session.

Creates and removes only its own test account, resume, session and dependent rows.
Uses the platform model for one real code review, with no user secrets printed.
"""
import json
import secrets

import httpx
from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.models import (Answer, CodeSubmission, InterviewOperation, InterviewSession,
                        LLMUsage, Question, Resume, ScoreReport, User, UserLlmSetting)
from app.schemas.interview import InterviewState, PerQuestion
from app.services.auth_service import hash_password
from app.services.code_judger import get_problem
from app.services.question_bank import build_problem_view

uid = sid = rid = None
username = '_judge_check_' + secrets.token_hex(6)
password = secrets.token_urlsafe(24)
slug = 'two-sum'
problem = get_problem(slug)
view = build_problem_view(slug)
assert problem and view
# The stored reference can be a deliberately slow brute-force oracle for small
# random cases. Submit an O(n) implementation to exercise the performance tier.
solution = '''class Solution:
 def twoSum(self, nums, target):
  seen = {}
  for i, value in enumerate(nums):
   if target - value in seen:
    return [seen[target - value], i]
   seen[value] = i
  return []
'''

def expect(response, status=200):
    assert response.status_code == status, (response.request.url.path, response.status_code, response.text[:400])
    return response.json()

try:
    with SessionLocal() as db:
        user = User(username=username,password_hash=hash_password(password),is_test=1,
                    is_admin=0,platform_quota=0)
        db.add(user)
        db.flush()
        uid = user.id
        resume = Resume(user_id=uid,filename='temporary-judge-check.txt',raw_text='Temporary deployment check',profile_json='{}')
        db.add(resume)
        db.flush()
        rid = resume.id
        session = InterviewSession(user_id=uid,resume_id=rid,interview_mode='full',interview_type='full',
                                   status='active',billing_source='legacy',quota_state='none',question_count=4)
        db.add(session)
        db.flush()
        sid = session.id
        state = InterviewState(sid,resume.raw_text,{},stage='ASKING',total_rounds=4)
        state.plan = [{'qid':f'q{i}','type':'coding','slug':slug,'topic':view['title'],
                       'text':view['description'],'rubric':{}} for i in (1,2)]
        state.per_question = {f'q{i}':PerQuestion().to_dict() for i in (1,2)}
        session.state_json = json.dumps(state.to_dict(),ensure_ascii=False)
        session.plan_json = json.dumps(state.plan,ensure_ascii=False)
        db.commit()
    with httpx.Client(base_url='https://deeplyask.online',timeout=240) as client:
        auth = expect(client.post('/api/auth/login',json={'username':username,'password':password}))
        client.headers['Authorization'] = 'Bearer '+auth['access_token']
        path = f'/api/interview/session/{sid}'
        snapshot = expect(client.get(path))
        payload = {'slug':slug,'code':solution,'language':'python','coding_mode':'function'}
        result = expect(client.post(path+'/code/run',json=payload))
        assert result['verdict']=='passed' and result['passed']==result['total'],result
        print('HTTPS_CODE_RUN_PASSED',flush=True)
        wrong = {**payload,'code':'class Solution:\n def twoSum(self, nums, target): return []'}
        result = expect(client.post(path+'/code/run',json=wrong))
        assert result['verdict']=='wrong_answer',result
        print('HTTPS_WRONG_ANSWER_DETECTED',flush=True)
        submit = {**payload,'submission_id':'judge-check-'+secrets.token_hex(8),
                  'expected_version':snapshot['version']}
        result = expect(client.post(path+'/code/submit',json=submit))
        assert result['judge']['final']=='accepted',result['judge']
        assert result['judge']['hidden']['verdict']=='passed'
        assert result['stage']=='ASKING' and not result['finished']
        replay = expect(client.post(path+'/code/submit',json=submit))
        assert replay==result
        with SessionLocal() as db:
            session = db.get(InterviewSession,sid)
            assert session.current_q_index==1 and session.rounds_used==1
            assert db.scalar(select(func.count()).select_from(CodeSubmission).where(CodeSubmission.session_id==sid))==1
            assert db.scalar(select(func.count()).select_from(Answer).where(Answer.session_id==sid))==1
            assert db.get(User,uid).platform_quota==0
        print(json.dumps({'result':'HTTPS_CODE_SUBMIT_PASSED','judge':result['judge']['final'],
                          'hidden':result['judge']['hidden']['verdict'],
                          'performance':result['judge']['performance']['verdict'],
                          'real_model_review':bool(result['review']),
                          'session_advanced_once':True,'retry_idempotent':True}),flush=True)
finally:
    if uid is not None:
        with SessionLocal() as db:
            if sid is not None:
                for model in (CodeSubmission,Answer,ScoreReport,InterviewOperation,Question):
                    db.execute(delete(model).where(model.session_id==sid))
            db.execute(delete(LLMUsage).where(LLMUsage.user_id==uid))
            if sid is not None:
                db.execute(delete(InterviewSession).where(InterviewSession.id==sid,InterviewSession.user_id==uid))
            if rid is not None:
                db.execute(delete(Resume).where(Resume.id==rid,Resume.user_id==uid))
            db.execute(delete(UserLlmSetting).where(UserLlmSetting.user_id==uid))
            db.execute(delete(User).where(User.id==uid,User.username==username,User.is_test==1))
            db.commit()
        print('TEMPORARY_CODING_TEST_DATA_REMOVED',flush=True)

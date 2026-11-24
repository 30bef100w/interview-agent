"""Real-model two-project planning in a disposable container, with isolated TG/logs.

Mount only the production question knowledge_base read-only. No production DB,
uploads or TG graph is mounted, and no production records are created.
"""
import json
import threading
import time

from app.api.interview import _read_create_progress
from app.services.create_timing_log import begin,finish
from app.services.interviewer_engine import InterviewEngine
from app.services.llm.client import OpenAiLlm

profile={'name':'Synthetic deployment check','experience_years':'2',
 'skills':['Java','Spring Boot','MySQL','Redis','Kafka'],
 'projects':[
  {'name':'电商订单与库存系统','role':'后端开发',
   'description':'使用 Java Spring Boot 和 MySQL 开发电商订单服务，使用 Redis 缓存商品和库存，Kafka 异步处理下单事件。',
   'tech_stack':['Java','Spring Boot','MySQL','Redis','Kafka'],
   'highlights':['Redis 缓存热点商品，使用数据库事务更新订单和库存。']},
  {'name':'企业内部知识库问答系统','role':'后端开发',
   'description':'为内部员工开发文档知识库问答服务，使用 RAG 检索文档，向量数据库存储嵌入，Redis 缓存检索结果。',
   'tech_stack':['Python','RAG','Redis'],
   'highlights':['对文档分段并构建向量检索，在生成回答时附上原文引用。']}]}
sid=1
begin(sid)
done=threading.Event()
def observe():
    last=None
    while not done.wait(1):
        value=_read_create_progress(sid)
        if value!=last:
            print(json.dumps({'progress':value},ensure_ascii=False),flush=True)
            last=value
thread=threading.Thread(target=observe,daemon=True); thread.start()
started=time.monotonic()
try:
    state,opening=InterviewEngine(OpenAiLlm()).create(sid,json.dumps(profile,ensure_ascii=False),profile,4,
                                                     'full','full',target_role='Java后端工程师',skip_coding=True)
    finish(sid)
    assert state.plan and state.retrieval_diagnostics.get('backend')=='mgkg',state.retrieval_diagnostics.get('backend')
    print(json.dumps({'result':'REAL_MODEL_PLANNING_PASSED','elapsed_s':round(time.monotonic()-started,2),
                      'plan_count':len(state.plan),'retrieved_questions':len(state.retrieved_questions),
                      'projects':len(state.retrieval_diagnostics.get('projects',[])),
                      'chains':len(state.project_chains),'timings':state.create_timings,
                      'seed_ms':[p['seed_ms'] for p in state.retrieval_diagnostics['projects']]},ensure_ascii=False),flush=True)
finally:
    done.set(); thread.join(timeout=3)

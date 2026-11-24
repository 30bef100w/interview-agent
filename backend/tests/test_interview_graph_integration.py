"""Main interview entry: graph material is consumed and failures really fall back."""
import json
import pytest
from app.config import settings
from app.schemas.interview import InterviewState
from app.services import knowledge_retrieval as kr
from app.services.interviewer_engine import InterviewEngine
from app.services.graph_retrieval_runtime import _load_cached


class Model:
    def __init__(self):
        self.chain_prompts = []
        self.rerank_calls = 0

    def chat_json(self, system, user, **kwargs):
        if '目录：' in user:
            return {'scenes': [{'id': 'scene:shop', 'evidence': '商户', 'reason': '商户服务'}],
                    'concepts': [{'id': 'concept:agent', 'evidence': '智能体', 'reason': '智能体工具'}]}
        if '重排器' in system:
            self.rerank_calls += 1
            return {'ranking': [row['id'] for row in json.loads(user)['candidates']]}
        raise AssertionError('Unexpected model call')

    def chat_json_many(self, calls):
        self.chain_prompts = [user for _, user in calls]
        return [{'chains': [{'question': '智能体工具如何重试？', 'trigger': '失败', 'intent': '恢复'}]} for _ in calls]


@pytest.fixture
def engine_setup(monkeypatch, tmp_path):
    nodes = [{'id': 'concept:agent', 'name': '智能体', 'node_type': 'Concept'},
             {'id': 'concept:tools', 'name': '工具调用', 'node_type': 'Concept'},
             {'id': 'scene:shop', 'name': '商户服务', 'node_type': 'Scene'}]
    edges = [{'src_id': 'concept:agent', 'relation': 'HAS_SUBTOPIC', 'dst_id': 'concept:tools'}]
    for i in range(30):
        nodes.append({'id': f'q{i}', 'name': f'智能体工具执行第{i}类失败如何防止重复调用？', 'node_type': 'Question',
                      'properties': {'roles': ['agent_dev'], 'answer': str(i), 'original_tags': {'category': 'bagu'}}})
        edges.append({'src_id': f'q{i}', 'relation': 'TESTS', 'dst_id': 'concept:tools'})
        if i < 15:
            edges.append({'src_id': 'scene:shop', 'relation': 'HAS_QUESTION', 'dst_id': f'q{i}'})
    for name, rows in [('nodes.jsonl', nodes), ('edges.jsonl', edges)]:
        (tmp_path / name).write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf8')
    monkeypatch.setattr(settings, 'graph_snapshot_path', str(tmp_path))
    monkeypatch.setattr(settings, 'graph_retrieval_enabled', True)
    monkeypatch.setattr(settings, 'graph_rerank_enabled', True)
    monkeypatch.setattr(settings, 'tg_retrieval_enabled', True)
    monkeypatch.setattr(settings, 'tg_graph_path', str(tmp_path / 'tg.json'))
    _load_cached.cache_clear()
    engine = InterviewEngine(Model())
    monkeypatch.setattr(engine, '_filter_hits_by_llm', lambda roles, hits, **kw: hits)
    calls = []
    def retrieve(**kwargs):
        calls.append(kwargs)
        return [{'question': '智能体岗位如何设计工具参数校验与容错？', 'roles': ['agent_dev']}]
    monkeypatch.setattr(kr, 'retrieve', retrieve)
    monkeypatch.setattr(kr, 'search_questions', retrieve)
    def forbidden(*a, **kw): raise AssertionError('Legacy scene retrieval should not run')
    monkeypatch.setattr(kr, 'search_projects', forbidden)
    state = InterviewState(8, '', {'projects': [{'name': '商户智能体甲'}, {'name': '商户智能体乙'}]}, target_role='agent_dev')
    return engine, state, calls


def test_main_retrieval_uses_graph_and_chain_reuses_material(engine_setup, monkeypatch):
    engine, state, calls = engine_setup
    def forbidden(*a, **kw): raise AssertionError('Legacy B selector should not run')
    monkeypatch.setattr(engine, '_select_b_lane_query', forbidden)
    timings = {}
    engine._plan_retrieval(state, set(), timings)
    assert state.retrieval_diagnostics['backend'] == 'mgkg'
    assert '智能体工具执行' in state.retrieved_material
    assert engine.llm.rerank_calls == 2
    assert len(engine.llm.chain_prompts) == 2
    assert all('智能体工具执行' in user for user in engine.llm.chain_prompts)
    assert timings['graph_retrieval_s'] >= 0
    assert all(call.get('lane') != 'b' for call in calls)
    assert InterviewState.from_dict(state.to_dict()).retrieval_diagnostics == state.retrieval_diagnostics
    project_ids = engine._graph_project_question_ids
    bag = engine._graph_runtime.retrieve_bagu(domain_concept_ids=engine._graph_domain_concept_ids,
                                             exclude_question_ids=project_ids, roles=['agent_dev'], count=30)
    assert bag
    assert not ({h['graph_question_id'] for h in bag} & project_ids)


def test_missing_snapshot_calls_legacy_B(engine_setup, monkeypatch, tmp_path):
    engine, state, calls = engine_setup
    monkeypatch.setattr(settings, 'graph_snapshot_path', str(tmp_path / 'missing.zip'))
    chosen = []
    def fallback(*a, **kw):
        chosen.append(True)
        return ['商户服务'], ['Agent']
    monkeypatch.setattr(engine, '_select_b_lane_query', fallback)
    monkeypatch.setattr(kr, 'search_projects', lambda *a, **kw: [])
    engine._plan_retrieval(state, set())
    assert chosen
    assert any(call.get('lane') == 'b' for call in calls)
    assert state.retrieval_diagnostics['backend'] == 'legacy'
    assert state.retrieval_diagnostics['error'] == 'FileNotFoundError'
    assert engine._graph_runtime is None


def test_switch_off_makes_no_graph_model_calls(engine_setup, monkeypatch):
    engine, state, _ = engine_setup
    monkeypatch.setattr(settings, 'graph_retrieval_enabled', False)
    monkeypatch.setattr(engine, '_select_b_lane_query', lambda *a, **kw: ([], []))
    monkeypatch.setattr(kr, 'search_projects', lambda *a, **kw: [])
    engine._plan_retrieval(state, set())
    assert state.retrieval_diagnostics['backend'] == 'legacy'
    assert engine.llm.rerank_calls == 0


def test_seed_model_validation_failure_falls_back(engine_setup, monkeypatch):
    engine, state, calls = engine_setup
    monkeypatch.setattr(engine.llm, 'chat_json', lambda *a, **kw: {'scenes': [{'id': 'invented'}], 'concepts': []})
    monkeypatch.setattr(engine, '_select_b_lane_query', lambda *a, **kw: (['商户服务'], ['Agent']))
    monkeypatch.setattr(kr, 'search_projects', lambda *a, **kw: [])
    engine._plan_retrieval(state, set())
    assert state.retrieval_diagnostics['backend'] == 'legacy'
    assert state.retrieval_diagnostics['error'] == 'ValueError'
    assert any(call.get('lane') == 'b' for call in calls)


def test_graph_bagu_enters_existing_bank_question_flow(engine_setup, monkeypatch):
    engine, state, _ = engine_setup
    engine._plan_retrieval(state, set())
    def forbidden(*a, **kw): raise AssertionError('Legacy bagu recall should not run')
    monkeypatch.setattr(kr, 'pick_bagu_questions', forbidden)
    monkeypatch.setattr(engine, '_select_bagu_with_llm',
                        lambda rows, n, *a: [(rows[0], rows[0]['question'], '智能体工具恢复', '幂等')])
    items = engine._bagu_from_bank(1)
    assert len(items) == 1
    assert items[0]['from_bank'] is True
    assert items[0]['bank_question'].startswith('智能体工具执行')


def test_empty_graph_result_really_falls_back_instead_of_disabling_legacy(engine_setup, monkeypatch):
    from app.services.graph_retrieval_runtime import GraphRetrievalRuntime
    engine, state, calls = engine_setup
    monkeypatch.setattr(GraphRetrievalRuntime, 'retrieve_projects', lambda *a, **kw: {'hits': [], 'projects': []})
    monkeypatch.setattr(engine, '_select_b_lane_query', lambda *a, **kw: (['商户服务'], ['Agent']))
    monkeypatch.setattr(kr, 'search_projects', lambda *a, **kw: [])
    engine._plan_retrieval(state, set())
    assert state.retrieval_diagnostics['backend'] == 'legacy'
    assert any(call.get('lane') == 'b' for call in calls)
    assert engine._graph_runtime is None


@pytest.mark.parametrize('failure', ['empty', 'error'])
def test_empty_or_failed_graph_bagu_falls_back_and_excludes_project_questions(engine_setup, monkeypatch, failure):
    engine, state, _ = engine_setup
    engine._plan_retrieval(state, set())
    def graph_bagu(**kwargs):
        if failure == 'error': raise ValueError('unavailable leaf pool')
        return []
    monkeypatch.setattr(engine._graph_runtime, 'retrieve_bagu', graph_bagu)
    captured = []
    question = '智能体工具重试次数与退避策略如何设置？'
    def legacy(**kwargs):
        captured.append(kwargs)
        return [{'question': question, 'answer': '指数退避', 'roles': ['agent_dev']}]
    monkeypatch.setattr(kr, 'pick_bagu_questions', legacy)
    monkeypatch.setattr(engine, '_select_bagu_with_llm',
                        lambda rows, n, *a: [(rows[0], rows[0]['question'], '重试与退避', '指数退避')])
    result = engine._bagu_from_bank(1)
    assert result[0]['bank_question'] == question
    for qid in engine._graph_project_question_ids:
        assert kr._norm(engine._graph_runtime.graph.nodes[qid]['name']) in captured[0]['asked_norms']


def test_general_material_is_only_added_to_separate_planner_section(engine_setup, monkeypatch):
    from app.services.graph_retrieval_runtime import GraphRetrievalRuntime
    engine, state, _ = engine_setup
    question = '如果与同事发生冲突，你会怎么处理？'
    monkeypatch.setattr(GraphRetrievalRuntime, 'retrieve_general', lambda *a, **kw: [{'question': question}])
    engine._plan_retrieval(state, set())
    assert '仅供HR题规划' in engine._planner_user(state)
    assert question in engine._planner_user(state)
    assert all(row['question'] != question for row in state.retrieved_questions)


def test_original_questions_and_stored_tg_chains_reach_followup_together(engine_setup):
    """Exercise real graph recall, TG lookup and the follow-up prompt boundary."""
    from app.services.tg_graph import TraceGraphStore

    engine, state, _ = engine_setup
    store = TraceGraphStore()
    stored = store.ingest_chain(
        {'project': '历史商户智能体', 'chains': [
            {'intent': '历史幂等判断', 'problem': '如何识别同一工具请求？', 'when': '提到重复请求'},
            {'intent': '历史故障恢复', 'problem': '请求超时但已执行怎么办？', 'when': '提到超时重试'},
        ]},
        concept_anchor_ids=['concept:agent'],
    )
    first, second = [node['probe_id'] for node in stored['nodes']]
    store.record_trigger(first, session_id='historical-session')
    store.record_trigger(second, session_id='historical-session', previous_probe_id=first)

    engine._plan_retrieval(state, set())
    assert state.retrieval_diagnostics['backend'] == 'mgkg'
    assert state.retrieved_questions
    assert state.project_chains
    assert state.tg_material
    assert any(
        [node['id'] for node in chain] == [first, second]
        for material in state.tg_material for chain in material['chains']
    )

    # Session persistence must retain both sources before the next answer arrives.
    restored = InterviewState.from_dict(state.to_dict())
    restored.plan = [{'qid': 'q1', 'type': 'project', 'topic': '商户智能体甲',
                      'text': '工具调用失败时如何恢复？', 'rubric': '说明幂等与恢复边界'}]
    restored.per_question = {'q1': {'turns': []}}
    prompt = engine._question_context(restored, 'q1')
    assert '原始召回题目' in prompt
    original = next(item for item in restored.retrieved_questions
                    if item['question'].startswith('智能体工具执行'))
    assert original['question'] in prompt
    assert original['canonical_question_id'] in prompt
    assert 'TG 拷打网络' in prompt
    assert '历史幂等判断 → 历史故障恢复' in prompt
    assert first in prompt and second in prompt
    assert '本项目拷打链' in prompt
    assert '智能体工具如何重试？' in prompt

#!/usr/bin/env python3
"""Replay explicit index-review decisions; validate all 3,750 annotation mounts.

No LLM calls and no keyword-based generation of question labels. Semantic
choices live in semantic_index_review_v02.json; this script checks/replays them.
Original annotations and the v5 preview are never overwritten.
"""
from __future__ import annotations
import collections
import copy
import hashlib
import importlib.util
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[2]
DATA=ROOT/'backend/data'
POLICY=DATA/'semantic_index_review_v02.json'
SOURCE=ROOT/'data/graph_preview/2026-10-28-semantic-3750-v5'
OUT=ROOT/'data/index_review/2026-11-03'
DOC=ROOT/'docs/知识点完整索引与复核记录-2026-11-03.md'
spec=importlib.util.spec_from_file_location('original_builder',Path(__file__).with_name('build_semantic_question_graph.py'))
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)

def read(p):return json.loads(p.read_text())
def write(p,obj):p.write_text(json.dumps(obj,ensure_ascii=False,indent=2)+'\n')
def lines(p):return [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
def jsonl(p,rows):p.write_text(''.join(json.dumps(x,ensure_ascii=False,sort_keys=True)+'\n' for x in rows))

def run():
 OUT.mkdir(parents=True,exist_ok=True)
 policy=read(POLICY);norm=read(DATA/'semantic_concept_normalization_v01.json')
 aliases=norm['aliases']|policy['aliases']
 def canon(x):
  seen=set()
  while x in aliases and aliases[x]!=x:
   if x in seen:raise ValueError(('alias_cycle',x))
   seen.add(x);x=aliases[x]
  return x
 def expand(x):return [canon(y) for y in policy['splits'].get(x,[x])]
 old_nodes=lines(SOURCE/'nodes.jsonl');old_edges=lines(SOURCE/'edges.jsonl')
 old={n['id']:n for n in old_nodes}
 ontology,_=b.load_ontology(DATA)
 batch=ROOT/'data/knowledge_index_pilot/2026-10-28-batch4-10000'
 annotations={k:v for k,v in b.load_annotations(batch).items() if int(k[1:])<=3750}
 samples={r['sample_id']:r for _,r in b.jsonl(batch/'sample.jsonl') if r['sample_id'] in annotations}
 assert len(annotations)==len(samples)==3750
 # Read and resolve every recorded label, not just the most frequent labels.
 labels={};changes=[];excluded=[];all_concepts=set(ontology)|set(policy['new_nodes'])
 for sid,a in sorted(annotations.items()):
  raw=a['existing']+a['proposed'];technical=[]
  quarantine=[x for x in raw if x in policy['quarantine']]
  if sid in policy.get('question_quarantine',{}):quarantine.append('source_context_required')
  for x in raw:
   if x.startswith('proposed.scene.') or x.removeprefix('proposed.').split('.')[0] in b.FACET_PREFIXES:continue
   if x in policy['quarantine']:continue
   technical.extend(expand(x))
  over=policy['question_overrides'].get(sid,{})
  technical=[x for x in technical if x not in over.get('remove',[])]
  technical.extend(over.get('add',[]));technical=sorted(set(technical))
  if quarantine:
   excluded.append({'sample_id':sid,'reason_ids':quarantine,'original_labels':raw})
   technical=[]
  labels[sid]={'sample_id':sid,'concept_ids':technical,'original_labels':raw,
    'confidence':a['confidence'],'locator':a['locator'],
    'retrieval_status':'needs_source_context' if quarantine else 'indexed',
    'review_method':'full_registry_validation_and_explicit_policy',
    'semantic_second_pass':sid in policy.get('semantic_review_sample_ids',[]) or sid in policy['question_overrides']}
  all_concepts.update(technical)
 # Concepts with no current direct question remain valid category/index candidates.
 for n in old_nodes:
  if n['node_type']!='Concept':continue
  x=n['properties']['concept_id']
  if x in policy['quarantine'] or x in policy['splits']:continue
  all_concepts.add(canon(x))
 # Labels explicitly used as parents must exist; do not fabricate arbitrary names.
 parents={};parent_basis={};names={};kinds={}
 name_map=norm.get('names',{})|policy['names']
 for x in sorted(all_concepts):
  if x in ontology:
   names[x]=name_map.get(x,ontology[x]['name']);kinds[x]=ontology[x].get('kind','topic')
   parents[x]=[canon(y) for y in ontology[x].get('parents',[])];parent_basis[x]='original_index'
  elif x in policy['new_nodes']:
   n=policy['new_nodes'][x];names[x]=n['name'];kinds[x]=n['kind'];parents[x]=n['parents'];parent_basis[x]='reviewed_navigation'
  else:
   names[x]=name_map.get(x,b.candidate_name(x));kinds[x]='topic'
   ps=policy['parents'].get(x)
   if ps:parents[x]=[canon(y) for y in ps];parent_basis[x]='explicit_review'
   else:
    # Prefer an actual existing candidate ancestor before a broad category.
    parts=x.split('.')
    candidates=[canon('.'.join(parts[:i])) for i in range(len(parts)-1,1,-1)]
    c=next((z for z in candidates if z in all_concepts and z!=x),None)
    if c:parents[x]=[c];parent_basis[x]='existing_named_ancestor'
    elif x in norm.get('parents',{}):parents[x]=[canon(y) for y in norm['parents'][x]];parent_basis[x]='prior_explicit_parent'
    else:
     bare=x.removeprefix('proposed.');prefix=bare.split('.')[0]
     existing=b.proposed_parent(x,ontology)
     if existing:parents[x]=[existing];parent_basis[x]='existing_index_path'
     elif prefix in policy['prefix_parents']:parents[x]=[policy['prefix_parents'][prefix]];parent_basis[x]='reviewed_namespace_placement'
     else:raise ValueError(('unplaced_candidate',x))
 for x,ps in parents.items():
  for par in ps:
   if par not in all_concepts:raise ValueError(('missing_parent',x,par))
   if par==x:raise ValueError(('self_parent',x))
 # Reject cycles and compute every complete ancestry path (bounded by small registry).
 ancestry={};visiting=set()
 def ancestors(x):
  if x in visiting:raise ValueError(('hierarchy_cycle',x))
  if x in ancestry:return ancestry[x]
  visiting.add(x);a=set()
  for par in parents[x]:a.add(par);a.update(ancestors(par))
  visiting.remove(x);ancestry[x]=a;return a
 for x in all_concepts:ancestors(x)
 roots=sorted(x for x in all_concepts if not parents[x])
 assert all(kinds[x]=='navigation' for x in roots),(roots,kinds)
 # Do not remove broad TESTS just because a descendant is present. Hierarchy is
 # organizational, and a broad topic may be independently assessed in a multi-part question.
 before={sid:sorted(e['dst_id'].removeprefix('concept:') for e in old_edges if e['relation']=='TESTS' and e['src_id']=='question:'+sid) for sid in annotations}
 redundant=[]
 for sid,l in labels.items():
  for x in l['concept_ids']:
   if kinds[x]=='navigation':raise ValueError(('question_on_navigation',sid,x))
  ids=set(l['concept_ids'])
  pairs=[(x,y) for x in ids for y in ids if x!=y and x in ancestry[y]]
  if pairs:redundant.append({'sample_id':sid,'ancestor_pairs':sorted(pairs),'decision':'preserved_pending_question_level_semantic_review'})
  if before[sid]!=l['concept_ids']:
   changes.append({'sample_id':sid,'before':before[sid],'after':l['concept_ids'],
    'reason':policy['question_overrides'].get(sid,{}).get('reason','explicit_alias_split_or_quarantine_policy')})
 # Recreate preview using verified endpoints and explicit changes only.
 g=b.Graph()
 for n in old_nodes:
  if n['node_type']!='Concept':g.nodes[n['id']]=copy.deepcopy(n)
 for x in sorted(all_concepts):
  prior=old.get('concept:'+x,{})
  g.node('concept:'+x,'Concept',names[x],state=prior.get('state','draft'),
    concept_id=x,concept_kind=kinds[x],origin=prior.get('properties',{}).get('origin','index_review'),
    index_review_version=policy['version'],parent_basis=parent_basis[x])
 for n in g.nodes.values():
  if n['node_type']=='Question':
   sid=n['properties']['sample_id'];n['properties']['retrieval_status']=labels[sid]['retrieval_status']
   # Companies stay node properties; original full source records remain in Occurrence.
   n['properties']['companies']=samples[sid].get('company')
 for e in old_edges:
  if e['relation'] in ['HAS_SUBTOPIC','TESTS','INVOLVES']:continue
  if e['src_id'] in g.nodes and e['dst_id'] in g.nodes:g.edges[e['id']]=copy.deepcopy(e)
 for x,ps in parents.items():
  for par in ps:g.edge('concept:'+par,'HAS_SUBTOPIC','concept:'+x,{'basis':parent_basis[x],'review_version':policy['version']})
 for sid,l in labels.items():
  for x in l['concept_ids']:
   g.edge('question:'+sid,'TESTS','concept:'+x,{'basis':'reviewed_label_replay','original_labels':l['original_labels'],'annotation_locator':l['locator'],'confidence':l['confidence']})
 # Retain the original scene co-occurrence edges as candidates; do not promote to project facts.
 for e in old_edges:
  if e['relation']!='INVOLVES':continue
  x=e['dst_id'].removeprefix('concept:')
  if x in policy['quarantine']:continue
  for y in expand(x):
   if 'concept:'+y in g.nodes:g.edge(e['src_id'],'INVOLVES','concept:'+y,{'basis':'legacy_scene_cooccurrence_unverified'},state='draft')
 checks=g.check()
 counts=collections.Counter(n['node_type'] for n in g.nodes.values())
 degree=collections.defaultdict(set)
 for sid,l in labels.items():
  for x in l['concept_ids']:degree[x].add(sid)
 children=collections.defaultdict(list)
 for x,ps in parents.items():
  for par in ps:children[par].append(x)
 # Primary display path is for readability only; all other parents remain recorded.
 primary={x:ps[0] if ps else None for x,ps in parents.items()}
 def path(x):return (path(primary[x])+' / ' if primary[x] else '')+names[x]
 registry=[{'id':x,'name':names[x],'kind':kinds[x],'parents':parents[x],
   'primary_path':path(x),'direct_question_count':len(degree[x]),
   'review_status':'organized_not_fully_semantically_revalidated',
   'parent_basis':parent_basis[x]} for x in sorted(all_concepts)]
 alias_records=[{'source':x,'target':canon(x)} for x in sorted(aliases) if canon(x)!=x]
 report={
  'version':policy['version'],'source_question_count':3750,'all_annotation_mounts_validated':3750,
  'semantic_second_pass_questions':sum(l['semantic_second_pass'] for l in labels.values()),
  'semantic_review_scope':'对所有节点名称进行组织性检查；对3750条标签挂载作结构全检；对明确记录的题目作原题语义复核，未宣称全部3750题二次语义审阅。',
  'before_concepts':sum(n['node_type']=='Concept' for n in old_nodes),
  'after_concepts':len(all_concepts),'navigation_nodes':sum(kinds[x]=='navigation' for x in all_concepts),
  'changed_question_labels':len(changes),'quarantined_questions':len(excluded),
  'zero_direct_question_nodes':sum(not degree[x] for x in all_concepts),
  'all_nodes_reachable_from_navigation_roots':all(x in roots or bool(ancestry[x]&set(roots)) for x in all_concepts),
  'parent_assignment_methods':dict(collections.Counter(parent_basis.values())),
  'roots':roots,'graph_checks':checks,'node_counts':dict(counts),
  'ancestor_overlap_questions_preserved':len(redundant),
  'source_files':{f:hashlib.sha256((SOURCE/f).read_bytes()).hexdigest() for f in ['nodes.jsonl','edges.jsonl']},
  'policy_sha256':hashlib.sha256(POLICY.read_bytes()).hexdigest(),
 }
 write(OUT/'registry.json',registry);write(OUT/'review_report.json',report);write(OUT/'aliases.json',alias_records)
 jsonl(OUT/'annotations_reviewed.jsonl',labels.values());jsonl(OUT/'label_changes.jsonl',changes)
 jsonl(OUT/'quarantine.jsonl',excluded);jsonl(OUT/'ancestor_overlaps.jsonl',redundant)
 jsonl(OUT/'nodes.jsonl',sorted(g.nodes.values(),key=lambda x:x['id']))
 jsonl(OUT/'edges.jsonl',sorted(g.edges.values(),key=lambda x:x['id']))
 build_doc(report,registry,parents,primary,children,degree,g,policy,alias_records,excluded,changes)
 print(json.dumps(report,ensure_ascii=False,indent=2))

def build_doc(report,registry,parents,primary,children,degree,g,policy,alias_records,excluded,changes):
 byid={x['id']:x for x in registry}
 md=['# 深问：完整节点索引与复核记录','', '版本：2026-11-03.v02。范围：已有 S0001—S3750 标注；离线整理，尚未接入线上。','',
 '## 一、这份文档怎么看','',
 '每个知识点只登记一个稳定 ID；索引可有多个父节点。下面按一个主路径展开，其余父节点在同一行列出，不复制实体。题目可连接任意深度的技术节点，导航分类不挂题。括号内“直连题数”不含下级题目；题少、零直连都不是删除理由。','',
 '预设与候选仅表示来源，不能等同于已验证与未验证。本次整理未把所有候选批量升级为 active。层级表示组织性细分，不能当作逻辑上的前置依赖。','',
 '## 二、复核范围与结果','',
 f'- 已有标注：{report["source_question_count"]} 条，标签挂载结构全检：{report["all_annotation_mounts_validated"]} 条。',
 f'- 有原题语义复核记录：{report["semantic_second_pass_questions"]} 道；其余没有冒充逐题第二遍语义验收。',
 f'- 知识索引节点：原 {report["before_concepts"]} → 现 {report["after_concepts"]}，其中导航节点 {report["navigation_nodes"]} 个。数量增加可能来自补导航、恢复误合并的细分知识，不能把净数量当作质量指标。',
 f'- 标签发生变更：{report["changed_question_labels"]} 道。',
 f'- 隔离缺失上下文、纯字段值或非题目记录：{report["quarantined_questions"]} 道；原文与来源保留，不从原题库删除。',
 '- 所有知识索引节点均有导航根路径；无悬空边、无非法关系、无层级环。',
 f'- {report["ancestor_overlap_questions_preserved"]} 道题同时挂有祖先和后代知识点，已列入检查表；不能只凭层级自动删掉综合题的独立考点。','',
 '本次完整列出所有索引，但不把组织完成等同于全部题目语义正确。完整题干、答案正确性及所有项目关联仍需分别验证。','',
 '## 三、明确修订了什么','',
 '1. 同义项合并：HITL / Human-in-the-Loop、LCA 全称与缩写、FlashAttention、CoT、BatchNorm、Spring Boot 自动配置、Go 逃逸分析等。',
 '2. 撤销不当泛化：Java 线程池保留语言实现身份；PEFT 不再直接吞入“微调”；Self-correction、Reflexion 不再都吞入宽泛 Reflection。',
 '3. 比较关系不另造知识点：“SRP 与 OCP”“DIP 与 OCP”“LSP 与 OCP”分别挂到各自知识点，比较意图属于题目。',
 '4. Redis 哨兵、Cluster 挂到高可用；哈希槽挂到 Cluster；SDS、IntSet、ListPack 等挂到内部结构；细分不是同义，保留。',
 '5. Go/PHP 等新增细分按类型、内存、并发、运行时组织；框架 API 挂到具体框架，不都堆到 Agent 根节点。',
 '6. 修正明确错挂：BN 通用问题不强挂 Transformer；Spring 综合题无事务内容时移除事务标签；Self-Consistency 不等同于 Reflection。','',
 '## 四、后续标注必须遵守的流程','',
 '先查完整注册表和别名 → 定位技术/知识领域 → 逐层检查已有父子节点 → 判断同义、上下级或相关 → 复用已有 ID；只有确实缺失才新增，并同时指定父节点、定义、别名、区分项和依据题目。新候选立即登记到统一注册表，后续批次必须能看见；不能只查最初 263 个索引，也不能只检查字符串 ID。','',
 '双亲节点是同一实体的多入口。企业、岗位、来源、时间等保留为属性或筛选信息；不因企业筛选复制知识点。共享知识点不会自动把一个项目扩展成所有项目。','',
 '## 五、MG 完整知识索引','']
 def visit(x,depth=0):
  n=byid[x];extra=[byid[y]['name']+' ['+y+']' for y in parents[x][1:]]
  suffix=('；另属：'+'、'.join(extra)) if extra else ''
  md.append('  '*depth+'- '+n['name']+' `'+x+'`'+f'（直连 {len(degree[x])} 题'+('；导航' if n['kind']=='navigation' else '')+'）'+suffix)
  for child in sorted((y for y in children[x] if primary[y]==x),key=lambda y:(byid[y]['kind']!='navigation',byid[y]['name'].casefold(),y)):visit(child,depth+1)
 for root in report['roots']:
  md.extend(['','### '+byid[root]['name'],'']);visit(root)
 md.extend(['','## 六、KG 现有场景入口（完整列出，关联尚需核验）','',
 '以下是当前文件确实存在的场景，不伪造“黑马点评已建好”。行业类别与具体项目目前并存，后续应区分 scene_kind，但不增加默认的项目—模块—主题层级。候选名称可能仍是模板、功能或字段描述，列出不代表全部通过场景审核。项目直接连题优先；经知识点找到的题作为补充。旧 INVOLVES 为共现候选，尚未升级为确定项目知识。',''])
 for n in sorted((n for n in g.nodes.values() if n['node_type']=='Scene'),key=lambda n:n['id']):
  md.append('- '+n['name']+' `'+n['id']+'`（'+('配置场景' if n['properties'].get('scene_kind')=='business' else '候选场景，待项目身份核验')+'）')
 md.extend(['','## 七、非技术面试维度索引（完整列出）','','这些节点不混入技术知识树；保留原有面试维度分类，尚未逐项重构为最终题库分类。',''])
 for n in sorted((n for n in g.nodes.values() if n['node_type']=='InterviewFacet'),key=lambda n:n['id']):md.append('- '+n['name']+' `'+n['id']+'`')
 md.extend(['','## 八、岗位筛选索引（完整列出）','','岗位暂沿用原图的筛选配置；企业直接在题目属性内，不新增企业节点。',''])
 for n in sorted((n for n in g.nodes.values() if n['node_type']=='RoleGroup'),key=lambda n:n['name']):
  md.append('- '+n['name']+' `'+n['id']+'`')
  for e in g.edges.values():
   if e['relation']=='CONTAINS_ROLE' and e['src_id']==n['id']:
    r=g.nodes[e['dst_id']];md.append('  - '+r['name']+' `'+r['id']+'`')
 md.extend(['','## 九、别名与拆分记录（完整规则）','','别名行表示身份合并；父子关系不在此处冒充别名。',''])
 for a in alias_records:md.append('- `'+a['source']+'` → `'+a['target']+'`')
 for source,targets in policy['splits'].items():md.append('- 拆分 `'+source+'` → '+ ' + '.join('`'+x+'`' for x in targets))
 md.extend(['','## 十、隔离记录与可追溯产物','',
 '仅列记录 ID 和原因，不在协作文档转贴原始个人姓名、地址、手机号等字段值。',''])
 for q in excluded:md.append('- `'+q['sample_id']+'`：'+ '、'.join('`'+x+'`' for x in q['reason_ids'])+'；需恢复上下文。')
 md.extend(['','文件清单：','',
 '- `registry.json`：完整知识点 ID、名称、全部父节点、主路径和直连题数。',
 '- `annotations_reviewed.jsonl`：3750 条挂载复查结果与原标注定位。',
 '- `label_changes.jsonl`：标签修改前后，未修改原标注。',
 '- `ancestor_overlaps.jsonl`：综合题多层挂载候选，保留等待语义判断。',
 '- `quarantine.jsonl`：隔离记录及原因。',
 '- `nodes.jsonl` / `edges.jsonl`：整理后的离线图预览。',
 '- `semantic_index_review_v02.json`：可重放的显式决策规则。','',
 '本页列的是全部索引节点；3750 道题、3750 条原文出现记录和来源文档属于数据记录，不逐条冒充知识索引。无原文证明的场景关系不发布为事实。',''])
 DOC.write_text('\n'.join(md))
 # A short hierarchy-only text version and HTML for the knowledge platform editor.
 import html
 body=[]
 for line in md:
  if line.startswith('# '):body.append('<h1>'+html.escape(line[2:])+'</h1>')
  elif line.startswith('## '):body.append('<h2>'+html.escape(line[3:])+'</h2>')
  elif line.startswith('### '):body.append('<h3>'+html.escape(line[4:])+'</h3>')
  elif line.strip().startswith('- '):
   depth=(len(line)-len(line.lstrip()))//2
   body.append('<p>'+html.escape('　'*depth+'• '+line.strip()[2:].replace('`',''))+'</p>')
  elif line:body.append('<p>'+html.escape(line)+'</p>')
 (OUT/'document.html').write_text('<html><body>'+''.join(body)+'</body></html>')
 (OUT/'document.txt').write_text('\n'.join(line.replace('`','') for line in md))

if __name__=='__main__':run()

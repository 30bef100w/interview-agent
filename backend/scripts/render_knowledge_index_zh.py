import json,runpy,collections,html,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
SRC=ROOT/'data/index_review/2026-11-03'
OUT=ROOT/'data/index_review/2026-11-03-zh';OUT.mkdir(exist_ok=True)
lex=json.loads((ROOT/'backend/data/knowledge_index_translation_zh_v01.json').read_text())
initial_hashes={f:hashlib.sha256((SRC/f).read_bytes()).hexdigest() for f in ['registry.json','nodes.jsonl','edges.jsonl']}
reg=json.loads((SRC/'registry.json').read_text());nodes=[json.loads(l) for l in (SRC/'nodes.jsonl').read_text().splitlines()]
report=json.loads((SRC/'review_report.json').read_text());byid={n['id']:n for n in reg}
cn=lambda s:any('\u4e00'<=c<='\u9fff' for c in s)
def translated(key,old):
 key=key.removeprefix('facet:').removeprefix('scene:candidate:').removeprefix('proposed.')
 if key in lex['EXACT']:return lex['EXACT'][key]
 if cn(old):return old
 pre,_,tail=key.partition('.')
 assert tail in lex['PHRASES'],(key,old)
 assert pre in lex['PREFIX'],key
 return lex['PREFIX'][pre]+'：'+lex['PHRASES'][tail]
names={n['id']:translated(n['id'],n['name']) for n in reg}
other=[n for n in nodes if n['node_type'] in ['Scene','InterviewFacet','Role','RoleGroup']]
for n in other:names[n['id']]=translated(n['id'],n['name'])
assert all(cn(s) for s in names.values())
rows=[]
for n in reg:
 rows.append({**n,'display_name_zh':names[n['id']]})
for n in other:
 rows.append({'id':n['id'],'name':n['name'],'display_name_zh':names[n['id']],'node_type':n['node_type'],'state':n['state']})
(ROOT/'backend/data/knowledge_index_display_zh_v01.json').write_text(json.dumps({'version':'2026-11-03.zh.v01','purpose':'仅用于中文显示，不改变实体身份、节点状态、题目标签或图关系','nodes':rows},ensure_ascii=False,indent=2)+'\n')
md=[];body=[]
def heading(s,level=2):
 md.extend(['','#'*level+' '+s,'']);body.append(f'<h{level}>{html.escape(s)}</h{level}>')
def paragraph(s):md.extend(['',s,'']);body.append('<p>'+html.escape(s)+'</p>')
def item(s,depth=0,bold=False):
 md.append('  '*depth+'- '+('**'+s+'**' if bold else s))
 val=html.escape(s)
 if bold:val='<strong>'+val+'</strong>'
 body.append('<p>'+('　'*depth)+'• '+val+'</p>')
heading('深问：知识点与场景完整索引（中文阅读版）',1)
paragraph('整理日期：2026年11月3日。对应已有3750道题的离线索引；本版补充中文名称和阅读说明，未改动图结构与线上题库。')
heading('一、先看懂这份目录')
paragraph('“节点”就是目录里的一个知识点或分类。缩进表示下一级：例如“Redis → 高可用 → 集群 → 哈希槽”。知识点后面的“直接关联5题”只统计直接挂到该点的题目，不包含下级题目；“目录分类”只用于导航。')
paragraph('同一道题可以考多个知识点，也可以同时挂到大类和细分类。目录按一条主路径展开；另有入口的节点会注明“另可从……找到”，对应同一个节点。层级表示分类，不表示必须先学哪个。')
paragraph('MG（源题库图）按知识点组织原始题目；KG（项目场景索引图）从项目或场景出发，连接相关知识点或题目。两者引用同一批知识点，不各建一份。英文缩写保留在有助于识别的位置，技术编号和原名移到单独的对照附录。')
heading('二、目前整理到了哪一步')
for s in ['已有标注3750道，全部完成标签挂载结构检查；其中334道读取原题做了二次语义核查，其他题目尚未完成二次语义重审。', '知识目录共2209个节点，其中33个是导航分类；另有48个场景入口、286个非技术面试维度、24个岗位和9个岗位组，下面完整列出。','上轮复核修改了115道题的标签，隔离159条缺少上下文、只有字段值或不构成题目的记录；原文与来源均保留。','全部知识节点都有通向顶层目录的路径；检查未发现指向不存在节点的边、非法关系或层级循环。','1267道题同时关联大类和其下细分类，当前保留。题目少或零直接关联，不作为自动删除知识点的理由。']:
 item(s)
paragraph('原有2208个知识节点整理为2209个，包含补充导航和恢复误合并的细分知识点。节点数量变化不等于质量变化；目录完整也不等于每道题及场景关联都已审核正确。')
heading('三、知识点完整目录（MG）')
paragraph('按7个大类展开。加粗项下还有子节点；普通项是当前目录末端。目录末端不代表只有它能挂题。')
primary={n['id']:n['parents'][0] if n['parents'] else None for n in reg}
children=collections.defaultdict(list)
for x,p in primary.items():
 if p:children[p].append(x)
seen=[]
def visit(x,depth):
 assert x not in seen,x
 seen.append(x);n=byid[x]
 suffix='目录分类' if n['kind']=='navigation' else f'直接关联{n["direct_question_count"]}题'
 line=names[x]+'（'+suffix+'）'
 if len(n['parents'])>1:line+='；另可从“'+'”“'.join(names[p] for p in n['parents'][1:])+'”找到'
 item(line,depth,bool(children[x]))
 for child in sorted(children[x],key=lambda c:(byid[c]['kind']!='navigation',byid[c]['name'].casefold(),c)):visit(child,depth+1)
for root in report['roots']:
 heading(names[root],3)
 # The heading itself displays the root once; every other node is a directory row.
 seen.append(root)
 for c in sorted(children[root],key=lambda c:(byid[c]['kind']!='navigation',byid[c]['name'].casefold(),c)):visit(c,0)
assert len(seen)==2209 and set(seen)==set(byid) and len(set(seen))==2209
heading('四、项目与场景入口（KG，共48个）')
paragraph('这里按现有文件完整展示，并没有额外增加“项目—模块—主题”的固定层级。业务类别和具体项目目前仍并存；场景入口之间的分组仅为本文方便阅读，不增加图节点或图关系。')
paragraph('13个业务类别来自原配置，35个候选入口来自标注。候选中有点餐字段、功能或工作模式等细碎项，仍需判断能否作为独立项目场景；中文翻译不代表这些候选已通过审核。当前不能宣称“黑马点评”的项目图已建好。')
scenes=[n for n in other if n['node_type']=='Scene']
for title,candidate in [('原配置的业务类别（13个）',False),('从题目标注得到的候选入口（35个，待核验）',True)]:
 heading(title,3)
 for n in scenes:
  if n['id'].startswith('scene:candidate:')==candidate:item(names[n['id']])
paragraph('使用方式：先从简历识别具体项目或场景，优先找该场景直接关联的题目，再沿其知识点入口补充题目。经过共享知识点时限制方向、深度和分支数量，避免从一个项目任意扩散到其他项目。场景与知识点的旧关联目前仍是待核验的共现线索。')
heading('五、非技术面试维度（共286个）')
paragraph('这部分是“怎么介绍项目、如何说明贡献、怎么回答行为问题”等面试维度，独立于技术知识树。沿用原有分类并补中文，尚未完成逐项同义合并；名称相近或中文相同的条目可能仍对应不同原始记录，可在附录中区分。')
groups={'career':'职业与个人经历','communication':'沟通表达','information':'信息认知','interview':'面试准备与追问','logic':'逻辑推理题','product':'产品思考','project':'项目讲解与实践','user':'用户研究'}
facets=[n for n in other if n['node_type']=='InterviewFacet']
for pre,title in groups.items():
 arr=[n for n in facets if n['id'].startswith('facet:proposed.'+pre+'.')]
 heading(f'{title}（{len(arr)}个）',3)
 for n in arr:item(names[n['id']])
assert sum(sum(n['id'].startswith('facet:proposed.'+p+'.') for n in facets) for p in groups)==286
heading('六、岗位筛选目录（9个岗位组、24个岗位）')
paragraph('岗位用于筛选题目，不因岗位或企业不同复制技术知识点。企业标签保留在题目属性中。下面分组沿用原图配置。')
edges=[json.loads(l) for l in (SRC/'edges.jsonl').read_text().splitlines()]
role_ids=[]
for n in sorted((n for n in other if n['node_type']=='RoleGroup'),key=lambda n:n['name']):
 heading(names[n['id']],3)
 for e in edges:
  if e['relation']=='CONTAINS_ROLE' and e['src_id']==n['id']:
   item(names[e['dst_id']]);role_ids.append(e['dst_id'])
assert len(set(role_ids))==24
heading('七、上轮复核已做的调整与后续标注规则')
for s in ['合并确定同义项：人工介入（HITL）的全称与缩写、最近公共祖先（LCA）的全称与缩写，以及重复的高效注意力、思维链、批归一化、Spring Boot 自动配置和 Go 逃逸分析条目。','保留有区别的知识点：Java 线程池不丢失语言身份；参数高效微调不直接吞并到全部微调；自我纠错、经验反馈和一般反思不一律合成一个节点。','比较题分别关联其比较的知识点，不再把“两个原则的比较”另造为一个独立技术概念。','整理 Redis 层级：哨兵与集群归到高可用；哈希槽归到集群；动态字符串、整数集合、紧凑列表等归到内部结构。','整理语言和框架细分：Go、PHP 按类型、内存、并发、运行时组织；框架接口放到相应框架下。','修正有原题证据的错挂：一般批归一化问题不强挂到 Transformer；没有事务内容的 Spring 综合题移除事务标签；自一致性推理不等同于反思。']:
 item(s)
paragraph('以后打标签的顺序：先查完整目录和别名 → 找到所属领域 → 沿层级检查已有知识点 → 判断是同义、上下级还是相关概念 → 优先复用已有节点。确实缺失才新增，同时记录父节点、定义、别名、区别和依据题目；新增后立即更新统一目录，供下一批标注使用。')
paragraph('这次中文化只改展示与文档。节点身份、父子关系、题目标签、候选状态均沿用已有离线复核结果；不会因为显示名称相同就自动合并实体。')
heading('八、完整性与复核资料')
paragraph('已核对：知识目录2209项全部展示且各出现一次；48个场景、286个面试维度、9个岗位组和24个岗位全部覆盖。所有索引项均有中文名称或中文解释。多入口关系全部保留在节点对照附录中。')
paragraph('技术附录保存每个节点的中文名、原名、稳定编号、全部上级与直接关联题数；原始复核目录另保留标签修改清单、隔离记录和来源定位。本页不转贴原题中的姓名、电话、地址等个人字段。')
paragraph('全文结束｜中文阅读版 v1｜2026年11月3日')
mdtext='\n'.join(md)+'\n'
path=ROOT/'docs/知识点完整索引-中文阅读版-2026-11-03.md';path.write_text(mdtext)
(OUT/'document.html').write_text('<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><title>深问中文索引</title></head><body>'+''.join(body)+'</body></html>')
(OUT/'document.txt').write_text(mdtext)
# IDs and every original parent are available separately, away from the reading flow.
app=['# 中文节点名称与技术编号对照','', '仅改变显示名称，不改变实体、状态和关系。中文相同不自动表示同一实体。','', '| 中文名称 | 原名称 | 稳定编号 | 全部上级编号 | 直接关联题数 |','|---|---|---|---|---|']
for n in rows:
 esc=lambda s:str(s).replace('|','\\|').replace('\n',' ')
 app.append('| '+' | '.join(map(esc,[n['display_name_zh'],n['name'],n['id'],'、'.join(n.get('parents',[])),n.get('direct_question_count','—')]))+' |')
(ROOT/'docs/知识点索引-中文编号对照附录-2026-11-03.md').write_text('\n'.join(app)+'\n')
checks={'knowledge_nodes_displayed':len(seen),'knowledge_nodes_unique':len(set(seen)),'scene_count':len(scenes),'facet_count':len(facets),'role_count':len(set(role_ids)),'role_group_count':9,'all_display_names_have_chinese':all(cn(s) for s in names.values()),'source_registry_sha256':hashlib.sha256((SRC/'registry.json').read_bytes()).hexdigest(),'source_graph_hashes':{f:hashlib.sha256((SRC/f).read_bytes()).hexdigest() for f in ['nodes.jsonl','edges.jsonl']},'display_entries':len(rows),'md_characters':len(mdtext)}
assert all(hashlib.sha256((SRC/f).read_bytes()).hexdigest()==digest for f,digest in initial_hashes.items())
checks['source_files_unchanged']=True
(OUT/'coverage_check.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2)+'\n')
print(json.dumps(checks,ensure_ascii=False,indent=2));print('DOCUMENT',path)

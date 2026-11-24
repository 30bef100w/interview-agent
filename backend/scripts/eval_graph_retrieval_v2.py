#!/usr/bin/env python3
"""Larger 50-query retrieval benchmark with explicit stage latency.

Arms: original label score, bounded graph rules, and graph + semantic rerank.
The default semantic reranker is a local character n-gram proxy so the benchmark
is offline/reproducible. It is deliberately named ``semantic_proxy``; a real LLM
adapter can replace it, but this script never claims proxy latency is LLM latency.
Qrels come from official_queries.json text constraints, independently of graph
edges and labels. They are lexical diagnostic qrels, not human/LLM gold.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
import math
from pathlib import Path
import random
import statistics
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))
from app.services.graph_retrieval import GraphIndex, GraphRetriever, GraphRetrievalConfig, ProjectQuery
from app.services.knowledge_retrieval import _score_question
from app.services.semantic_retrieval import _cosine_sparse, _ngrams, question_corpus_text

ARMS = ("original_tags", "graph_rules", "graph_semantic_proxy")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")


def fp(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


CONCEPT_ALIASES = {
    "langgraph": "concept:agent.frameworks", "function calling": "concept:agent.tools",
    "tool calling": "concept:agent.tools", "mcp": "concept:mcp",
    "rag": "concept:rag", "bm25": "concept:rag.retrieval", "混合检索": "concept:rag.retrieval",
    "多智能体": "concept:agent.multi", "multi-agent": "concept:agent.multi", "multi agent": "concept:agent.multi",
    "记忆": "concept:agent.memory", "长期记忆": "concept:agent.memory.long_term",
    "react": "concept:agent.react", "prompt 注入": "concept:security.prompt_injection",
    "jailbreak": "concept:security.prompt_injection", "规划与执行": "concept:agent.plan_execute",
    "plan-and-execute": "concept:agent.plan_execute", "向量数据库": "concept:vector_search",
    "milvus": "concept:vector_search", "faiss": "concept:vector_search",
    "lora": "concept:llm.finetuning", "sft": "concept:llm.finetuning",
    "vllm": "concept:llm.serving", "kv cache": "concept:llm.kv_cache", "pagedattention": "concept:llm.kv_cache",
    "rlhf": "concept:llm.alignment", "dpo": "concept:llm.alignment",
    "秒杀": "concept:performance.seckill", "超卖": "concept:performance.inventory",
    "击穿": "concept:cache.breakdown", "穿透": "concept:cache.penetration", "雪崩": "concept:cache.avalanche",
    "rocketmq": "concept:mq.rocketmq_transaction", "事务消息": "concept:mq.rocketmq_transaction",
    "g1": "concept:java.gc_collectors", "cms": "concept:java.gc_collectors", "full gc": "concept:java.gc_collectors",
    "hashmap": "concept:java.collections", "concurrenthashmap": "concept:java.collections",
    "最左": "concept:mysql.index.composite", "覆盖索引": "concept:mysql.index.composite", "回表": "concept:mysql.index.lookup",
    "seata": "concept:distributed.transaction", "tcc": "concept:distributed.tcc",
    "循环依赖": "concept:spring", "三级缓存": "concept:spring",
    "goroutine": "concept:go", "gmp": "concept:go", "grpc": "concept:distributed.rpc",
    "长连接": "concept:network.streaming", "心跳": "concept:network.streaming",
    "hooks": "concept:react.hooks", "useeffect": "concept:react.hooks", "diff": "concept:react.virtual_dom",
    "宏任务": "concept:js.async", "微任务": "concept:js.async", "权限路由": "concept:frontend.state",
    "智能指针": "concept:cpp.memory", "shared_ptr": "concept:cpp.memory", "weak_ptr": "concept:cpp.memory",
    "自注意力": "concept:llm.transformer", "self-attention": "concept:llm.transformer", "位置编码": "concept:llm.position",
    "yolo": "concept:cv", "目标检测": "concept:cv", "spark": "concept:spark", "flink": "concept:flink",
    "数仓": "concept:data.warehouse", "拉链": "concept:data.warehouse", "xss": "concept:security.network",
    "csrf": "concept:security.network", "kubernetes": "concept:engineering.k8s", "k8s": "concept:engineering.k8s",
    "fastapi": "concept:python", "gil": "concept:python", "arc": "concept:mobile", "gcd": "concept:mobile",
    "pytest": "concept:engineering.quality", "mock": "concept:engineering.quality", "测试金字塔": "concept:engineering.quality",
}


def query_text(q):
    return " ".join(str(x) for x in [q.get("query_text", ""), *(q.get("skills") or []), q.get("target_role", "")] if x)


def resolve_seeds(graph: GraphIndex, q: dict) -> tuple[tuple[str, ...], tuple[str, ...]]:
    concepts = []
    blob = query_text(q).casefold()
    for alias, cid in CONCEPT_ALIASES.items():
        if alias.casefold() in blob and graph.typed(cid, "Concept"):
            concepts.append(cid)
    # Keep only the deepest explicit concept if a parent is also present.
    concepts = list(dict.fromkeys(concepts))
    parents = {cid: set(graph.incoming.get((cid, "HAS_SUBTOPIC"), ())) for cid in concepts}
    redundant = {p for cid in concepts for p in parents[cid] if p in concepts}
    concepts = tuple(x for x in concepts if x not in redundant)[:6]
    return concepts, ()


def original_rank(graph, q, cfg, seed):
    start = time.perf_counter(); scored = []
    for qid, node in graph.nodes.items():
        if node["node_type"] != "Question" or not graph.eligible(qid):
            continue
        props = node["properties"]
        row = {**props.get("original_tags", {}), "question": node["name"], "answer": props.get("answer"),
               "roles": props.get("roles", []), "era": props.get("era"), "company": props.get("company")}
        s = _score_question(row, set(q.get("roles") or []), None, [str(x).lower() for x in q.get("skills", [])],
                            set(q.get("scenes", [])), None, recall_boost_terms=[], lane="b")
        if s > 0: scored.append((s, qid))
    random.Random(seed).shuffle(scored); scored.sort(key=lambda x: x[0], reverse=True)
    candidates = [qid for _, qid in scored[:cfg.kg_candidate_limit + cfg.mg_candidate_limit]]
    return {"selected": candidates[:cfg.final_limit], "candidates": candidates,
            "latency": {"total_ms": (time.perf_counter()-start)*1000, "scan_ms": (time.perf_counter()-start)*1000,
                         "rerank_ms": 0.0, "quota_ms": 0.0}}


def graph_rank(graph, q, cfg, seed, semantic=False):
    concepts, scenes = resolve_seeds(graph, q)
    query = ProjectQuery(project_id=q["id"], project_text=q["query_text"], concept_ids=concepts, scene_ids=scenes)
    start = time.perf_counter()
    # Generate a large candidate pool with the same bounded graph traversal.
    traversal_cfg = GraphRetrievalConfig(**{**vars(cfg), "final_limit": cfg.kg_candidate_limit + cfg.mg_candidate_limit,
                                             "kg_final_quota": 1, "mg_final_quota": 1})
    raw = GraphRetriever(graph).project_retrieve(query, config=traversal_cfg, seed=seed)
    recall_ms=(time.perf_counter()-start)*1000
    candidates = raw["candidates"]
    rerank_start=time.perf_counter()
    if semantic:
        qvec = _ngrams(query_text(q)); scored=[]
        for item in candidates:
            text = f"{item.get('question','')} {item.get('answer') or ''}"
            lexical = _cosine_sparse(qvec, _ngrams(text))
            # Keep a small structural prior; semantic text must dominate.
            scored.append((0.85*lexical + 0.15*(item.get("score", 0)/100.0), item))
        random.Random(seed).shuffle(scored); scored.sort(key=lambda x:x[0], reverse=True)
        candidates=[item for _,item in scored]
    rerank_ms=(time.perf_counter()-rerank_start)*1000
    quota_start=time.perf_counter(); selected=candidates[:cfg.final_limit]; quota_ms=(time.perf_counter()-quota_start)*1000
    return {"selected":[x["question_id"] for x in selected],
            "candidates":[x["question_id"] for x in candidates],
            "latency":{"total_ms":(time.perf_counter()-start)*1000,"recall_ms":recall_ms,
                        "rerank_ms":rerank_ms,"quota_ms":quota_ms},
            "seed_ids":{"concept":concepts,"scene":scenes}}


def qrel(q, node):
    props=node["properties"]; text=f"{node['name']} {props.get('answer') or ''}".casefold()
    if q.get("roles") and props.get("roles") and not (set(q["roles"]) & set(props.get("roles") or [])):
        return 0
    if any(str(b).casefold() in text for b in q.get("negatives") or []): return 0
    hits=sum(1 for p in q.get("positives") or [] if str(p).casefold() in text)
    return 2 if hits >= int(q.get("min_positives", 1)) else 0


def dcg(vals): return sum((2**v-1)/math.log2(i+2) for i,v in enumerate(vals))


def prepare(protocol_path, out):
    protocol=read_json(protocol_path); graph_dir=ROOT/protocol["graph"]
    graph=GraphIndex.from_directory(graph_dir, include_drafts=False); cfg=GraphRetrievalConfig(**protocol["config"])
    nodes=graph.nodes; runs=[]; all_rows=[]
    for q in protocol["queries"]:
        for seed in protocol["seeds"]:
            for arm in ARMS:
                if arm=="original_tags": result=original_rank(graph,q,cfg,seed)
                elif arm=="graph_rules": result=graph_rank(graph,q,cfg,seed,False)
                else: result=graph_rank(graph,q,cfg,seed,True)
                result.update(query_id=q["id"],seed=seed,arm=arm)
                runs.append(result)
                for rank,qid in enumerate(result["selected"],1):
                    all_rows.append({"query_id":q["id"],"seed":seed,"arm":arm,"rank":rank,"question_id":qid,
                                     "grade":qrel(q,nodes[qid])})
    out.mkdir(parents=True,exist_ok=False)
    write_json(out/"protocol.json",protocol); write_json(out/"runs.json",runs); write_json(out/"judged_rows.json",all_rows)
    write_json(out/"manifest.json",{"graph_sha256":{n:fp(graph_dir/n) for n in ("nodes.jsonl","edges.jsonl")},
      "query_count":len(protocol["queries"]),"runs":len(runs),"arms":ARMS,
      "qrels":"official_queries.json deterministic text constraints; independent of graph labels/edges",
      "semantic_mode":"local_char_ngram_proxy (not an LLM)"})
    print(json.dumps({"out":str(out),"queries":len(protocol["queries"]),"runs":len(runs)},ensure_ascii=False))


def score(run_dir):
    run_dir=Path(run_dir); protocol=read_json(run_dir/"protocol.json"); runs=read_json(run_dir/"runs.json"); rows=read_json(run_dir/"judged_rows.json")
    per=[]
    for r in runs:
        x=[z for z in rows if z["query_id"]==r["query_id"] and z["seed"]==r["seed"] and z["arm"]==r["arm"]]
        vals=[z["grade"] for z in sorted(x,key=lambda z:z["rank"])]
        per.append({"query_id":r["query_id"],"seed":r["seed"],"arm":r["arm"],"p_at_8":sum(v==2 for v in vals[:8])/min(8,len(vals)),
                    "useful_at_8":sum(v>=1 for v in vals[:8])/min(8,len(vals)),"ndcg_at_8":dcg(vals[:8])/dcg(sorted(vals,reverse=True)[:8]) if any(vals) else 0,
                    "p_at_20":sum(v==2 for v in vals[:20])/min(20,len(vals)),"p_at_50":sum(v==2 for v in vals[:50])/min(50,len(vals)),
                    "fill_at_8":min(len(vals),8)/8,"fill_at_20":min(len(vals),20)/20,"fill_at_50":min(len(vals),50)/50,
                    "candidate_count":len(r["candidates"]),**r["latency"]})
    metrics=["p_at_8","useful_at_8","ndcg_at_8","p_at_20","p_at_50","fill_at_8","fill_at_20","fill_at_50","candidate_count","total_ms","recall_ms","rerank_ms","quota_ms"]
    def agg(items):return {m:statistics.mean(x[m] for x in items) for m in metrics}
    summary={a:agg([x for x in per if x["arm"]==a]) for a in ARMS}
    slices={}
    for s in sorted({q.get("slice","all") for q in protocol["queries"]}):
        ids={q["id"] for q in protocol["queries"] if q.get("slice","all")==s}
        slices[s]={a:agg([x for x in per if x["arm"]==a and x["query_id"] in ids]) for a in ARMS}
    result={"query_count":len(protocol["queries"]),"seed_count":len(protocol["seeds"]),"runs":len(runs),"summary":summary,"slices":slices,"per_run":per,
      "latency_note":"original total=full scan+sort; graph recall=bounded BFS; graph_semantic_proxy rerank=local ngram over graph candidates. No LLM/network latency is included.",
      "qrel_note":"official_queries deterministic text qrels are a larger diagnostic set, not independent LLM/human judgments."}
    write_json(run_dir/"scores.json",result)
    print(json.dumps(result["summary"],ensure_ascii=False,indent=2))


def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("prepare");a.add_argument("--protocol",type=Path,default=ROOT/"backend/data/eval/graph_retrieval_v2/protocol.json");a.add_argument("--out",type=Path,required=True)
    b=sub.add_parser("score");b.add_argument("--run",type=Path,required=True)
    args=p.parse_args(); prepare(args.protocol,args.out) if args.cmd=="prepare" else score(args.run)

if __name__=="__main__":main()

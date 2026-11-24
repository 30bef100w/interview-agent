#!/usr/bin/env python3
"""Offline frozen MG/KG retrieval experiment: prepare pools, then score AI judgments.

No API calls, production wiring, graph edits, or automatic semantic judgments.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
import math
from pathlib import Path
import re
import statistics
import sys
import time

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
from app.services import knowledge_retrieval as kr
from app.services.job_roles import resolve_target_roles, resolve_company_id
from app.services.recall_boost import build_recall_boost_terms

ARMS = ("legacy_tags", "flat_semantic", "mgkg")
LIMITS = {"depth": 2, "nodes": 120, "edges": 1800, "branches": 24, "candidates": 400, "anchors": 8}


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def jsonl(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm(text):
    return re.sub(r"[^a-z0-9\u4e00-\u9fff]+", "", str(text).lower())


def aliases(name):
    values = {str(name)}
    # Generated names such as "rag / advanced" are paths, not synonym lists.
    if not re.match(r"^[a-z0-9_]+ / [a-z0-9_ /-]+$", str(name)):
        values.update(re.split(r"[/、，：:（）()与]", str(name)))
        suffix = re.sub(r"^[A-Za-z][A-Za-z0-9_-]*\s+", "", str(name))
        if suffix != str(name):
            values.update(re.split(r"[、，与]", suffix))
    return {norm(v) for v in values if len(norm(v)) >= 2}


class GraphIndex:
    """Read only typed forward paths; TESTS is indexed in reverse to find questions."""

    def __init__(self, nodes, edges, displays, canonical, eligible):
        self.nodes = {n["id"]: n for n in nodes}
        self.children, self.parents, self.tests = defaultdict(set), defaultdict(set), defaultdict(set)
        self.scene_questions, self.scene_concepts = defaultdict(set), defaultdict(set)
        self.eligible, self.canonical = set(eligible), canonical
        for e in edges:
            src, dst, relation = e["src_id"], e["dst_id"], e["relation"]
            if relation in {"HAS_SUBTOPIC", "COVERS_TOPIC"}:
                self.children[src].add(dst)
                if relation == "HAS_SUBTOPIC":
                    self.parents[dst].add(src)
            elif relation == "TESTS":
                sid = canonical.get(src.removeprefix("question:"))
                if sid in self.eligible:
                    self.tests[dst].add(sid)
            elif relation == "HAS_QUESTION":
                sid = canonical.get(dst.removeprefix("question:"))
                if sid in self.eligible:
                    self.scene_questions[src].add(sid)
            elif relation == "INVOLVES":
                self.scene_concepts[src].add(dst)
        self.aliases = {}
        for node in nodes:
            kind, nid = node["node_type"], node["id"]
            if kind not in {"Concept", "Scene"}:
                continue
            names = aliases(node["name"]) | aliases(displays.get(nid, ""))
            if kind == "Concept":
                bare = nid.removeprefix("concept:")
                if "." not in bare and len(bare) >= 2:
                    names.add(norm(bare))
                if not bare.startswith(("proposed.", "nav.")):
                    leaf = bare.rsplit(".", 1)[-1]
                    if re.fullmatch(r"[a-z]{2,12}", leaf):
                        names.add(leaf)
            self.aliases[nid] = names
        # A shared ancestor name is not a distinct alias for each descendant.
        for nid in self.aliases:
            pending, seen = list(self.parents[nid]), set()
            while pending:
                parent = pending.pop()
                if parent in seen:
                    continue
                seen.add(parent)
                self.aliases[nid] -= self.aliases.get(parent, set())
                pending.extend(self.parents[parent])

    def resolve(self, query):
        skills, scene_names = {norm(s) for s in query.get("skills", [])}, {norm(s) for s in query.get("scenes", [])}
        text, blob = query["query_text"].lower(), norm(query["query_text"])

        def raw_match(alias):
            if re.fullmatch(r"[a-z0-9]+", alias):
                return bool(re.search(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", text))
            return len(alias) >= 3 and alias in blob

        exact = {nid: max((len(a) for a in names if a in (scene_names if self.nodes[nid]["node_type"] == "Scene" else skills)), default=0)
                 for nid, names in self.aliases.items()}
        use_exact = {kind: any(exact[nid] for nid in self.aliases if self.nodes[nid]["node_type"] == kind)
                     for kind in ("Concept", "Scene")}
        scores = {nid: exact[nid] if use_exact[self.nodes[nid]["node_type"]]
                  else max((len(a) for a in names if raw_match(a)), default=0)
                  for nid, names in self.aliases.items()}
        concepts = [nid for nid, score in scores.items() if score and self.nodes[nid]["node_type"] == "Concept"]
        # If both an ancestor and a more specific concept are explicitly matched, keep the latter.
        matched = set(concepts)
        redundant = set()
        for cid in concepts:
            pending, seen = list(self.parents[cid]), set()
            while pending:
                parent = pending.pop()
                if parent in seen:
                    continue
                seen.add(parent)
                if parent in matched:
                    redundant.add(parent)
                pending.extend(self.parents[parent])
        concepts = sorted(matched - redundant, key=lambda x: (-scores[x], x))[:LIMITS["anchors"]]
        scenes = sorted((nid for nid, score in scores.items() if score and self.nodes[nid]["node_type"] == "Scene"),
                        key=lambda x: (-scores[x], x))[:LIMITS["anchors"]]
        return concepts, scenes, scores

    def candidates(self, query, *, flat=False):
        concepts, scenes, scores = self.resolve(query)
        selected, traces = set(), defaultdict(list)
        visited, expanded, capped = set(), 0, False

        def add(sid, path):
            nonlocal capped
            if sid in selected:
                if path not in traces[sid] and len(traces[sid]) < 4:
                    traces[sid].append(path)
            elif len(selected) < LIMITS["candidates"]:
                selected.add(sid)
                traces[sid].append(path)
            else:
                capped = True

        def priority(nid):
            return (-scores.get(nid, 0), nid)

        for scene in scenes:
            for sid in sorted(self.scene_questions[scene]):
                if expanded >= LIMITS["edges"]:
                    capped = True
                    break
                expanded += 1
                add(sid, [scene, "HAS_QUESTION", sid])
        frontier = deque((cid, 0, [cid]) for cid in concepts)
        if not flat:
            for scene in scenes:
                for cid in sorted(self.scene_concepts[scene], key=priority)[:LIMITS["branches"]]:
                    if expanded >= LIMITS["edges"]:
                        capped = True
                        break
                    expanded += 1
                    frontier.append((cid, 0, [scene, "INVOLVES", cid]))
        while frontier and len(visited) < LIMITS["nodes"] and expanded < LIMITS["edges"]:
            cid, depth, path = frontier.popleft()
            if cid in visited:
                continue
            visited.add(cid)
            for sid in sorted(self.tests[cid]):
                if expanded >= LIMITS["edges"]:
                    capped = True
                    break
                expanded += 1
                add(sid, path + ["reverse_TESTS", sid])
            if flat or depth >= LIMITS["depth"]:
                continue
            for child in sorted(self.children[cid], key=priority)[:LIMITS["branches"]]:
                if expanded >= LIMITS["edges"]:
                    capped = True
                    break
                expanded += 1
                frontier.append((child, depth + 1, path + ["topic_forward", child]))
        capped = capped or bool(frontier)
        return selected, {"concept_anchors": concepts, "scene_anchors": scenes,
                          "visited_concepts": len(visited), "expanded_edges": expanded,
                          "candidate_count": len(selected), "budget_capped": capped,
                          "paths": dict(traces)}


def retrieve(bank, query, k):
    """Same production lane=b scoring, pool and diversification in every arm."""
    previous = kr.load_questions
    kr.load_questions = lambda: bank
    try:
        return kr.retrieve(roles=resolve_target_roles(query.get("target_role", "")) or None,
                           company=resolve_company_id(query.get("target_company", "")),
                           skills=query.get("skills", []), scenes=query.get("scenes", []),
                           top_n=k, pool_size=40, min_score=10, lane="b",
                           recall_boost_terms=build_recall_boost_terms(query["query_text"]))
    finally:
        kr.load_questions = previous


def prepare(args):
    out = args.out
    if out.exists():
        raise ValueError("choose a fresh output directory; frozen runs are not overwritten")
    nodes_file, edges_file = args.graph / "nodes.jsonl", args.graph / "edges.jsonl"
    nodes, edges, source = jsonl(nodes_file), jsonl(edges_file), jsonl(args.source)
    questions = {n["properties"]["sample_id"]: n for n in nodes if n["node_type"] == "Question"}
    source = [r for r in source if r["sample_id"] in questions]
    if len(source) != len(questions):
        raise ValueError("source and graph question IDs differ")
    canonical, by_text, bank = {}, {}, []
    excluded = Counter()
    for row in source:
        sid = row["sample_id"]
        if questions[sid]["properties"].get("retrieval_status") == "needs_source_context":
            excluded["quarantine"] += 1
            continue
        if kr._is_noisy(row):
            excluded["shared_production_noise_filter"] += 1
            continue
        text = kr._question_norm(row)
        if text in by_text:
            canonical[sid] = by_text[text]
            excluded["same_question_text"] += 1
        else:
            by_text[text] = sid
            canonical[sid] = sid
            bank.append(row)
    display_rows = read_json(args.displays)["nodes"]
    display_map = {}
    for row in display_rows:
        nid = row["id"] if row["id"].startswith(("scene:", "facet:", "role:")) else "concept:" + row["id"]
        display_map[nid] = row.get("display_name_zh", row.get("name", ""))
    index = GraphIndex(nodes, edges, display_map, canonical, [r["sample_id"] for r in bank])
    queries = read_json(args.queries)["queries"]
    if len({q["id"] for q in queries}) != len(queries):
        raise ValueError("duplicate query ID")
    runs, pool = [], []
    lookup = {r["sample_id"]: r for r in bank}
    for query in queries:
        pooled = set()
        for arm in ARMS:
            start = time.perf_counter()
            if arm == "legacy_tags":
                candidates, diagnostic = bank, {"candidate_count": len(bank)}
            else:
                ids, diagnostic = index.candidates(query, flat=arm == "flat_semantic")
                candidates = [r for r in bank if r["sample_id"] in ids]
            hits = retrieve(candidates, query, args.k)
            elapsed = (time.perf_counter() - start) * 1000
            ids = [r["sample_id"] for r in hits]
            pooled.update(ids)
            runs.append({"query_id": query["id"], "arm": arm, "ranked_ids": ids,
                         "elapsed_ms": round(elapsed, 3), "diagnostic": diagnostic})
        for sid in sorted(pooled, key=lambda s: hashlib.sha256((query["id"] + s).encode()).hexdigest()):
            row = lookup[sid]
            pool.append({"query_id": query["id"], "sample_id": sid,
                         "question": row["question"], "answer_excerpt": str(row.get("answer") or "")[:450],
                         "source_file": row.get("source_file")})
    out.mkdir(parents=True)
    write_json(out / "queries.json", {"queries": queries})
    write_jsonl(out / "runs.jsonl", runs)
    write_jsonl(out / "blind_pool.jsonl", pool)
    frozen = {str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p): sha(p)
              for p in (nodes_file, edges_file, args.source, args.queries, args.displays,
                        Path(__file__), Path(kr.__file__), BACKEND / "data/job_roles.json",
                        BACKEND / "data/project_scenes.json")}
    write_json(out / "manifest.json", {"schema_version": 1, "k": args.k, "graph_questions": len(questions),
               "eligible_unique_questions": len(bank), "exclusions": dict(excluded), "query_count": len(queries),
               "pool_pairs": len(pool), "limits": LIMITS, "arms": ARMS, "input_hashes": frozen,
               "artifact_hashes": {name: sha(out / name) for name in ("queries.json", "runs.jsonl", "blind_pool.jsonl")},
               "edge_state_policy": "include active and draft edges from pinned offline snapshot; not publication approval",
               "baseline": "production lane=b retrieve on same eligible bank, not full online planner/LLM pipeline",
               "ranking": "same scorer and diversification across arms; graph only changes candidate set",
               "anchor_mapping": "deterministic names/display aliases from raw query; no query-specific oracle IDs",
               "timing": "single-process warm local diagnostic, excludes index construction; not production SLA"})
    print(json.dumps({"out": str(out), "queries": len(queries), "pool_pairs": len(pool),
                      "eligible": len(bank), "exclusions": dict(excluded)}, ensure_ascii=False, indent=2))


def metrics(ids, grades, k):
    values = [grades[sid] for sid in ids[:k]]
    positive = sum(g >= 1 for g in values)
    strict = sum(g == 2 for g in values)
    dcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(values))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(i + 2) for i, g in enumerate(ideal))
    first = next((1 / (i + 1) for i, g in enumerate(values) if g >= 1), 0.0)
    available = sum(g >= 1 for g in grades.values())
    return {"precision_at_k": positive / k, "strict_precision_at_k": strict / k,
            "ndcg_at_k_pooled": dcg / idcg if idcg else None,
            "mrr_at_k": first, "pool_coverage_at_k": positive / available if available else None,
            "returned": len(values), "empty": int(not values), "pool_relevant": available}


def score(args):
    run_dir = args.out
    manifest = read_json(run_dir / "manifest.json")
    for name, expected in manifest["artifact_hashes"].items():
        if sha(run_dir / name) != expected:
            raise ValueError(f"frozen artifact changed: {name}")
    pool = jsonl(run_dir / "blind_pool.jsonl")
    expected = {(p["query_id"], p["sample_id"]) for p in pool}
    judgments = jsonl(args.judgments)
    grades, reasons = {}, {}
    for row in judgments:
        key = row["query_id"], row["sample_id"]
        if key not in expected or key in grades:
            raise ValueError(f"unexpected or duplicate judgment: {key}")
        if type(row["grade"]) is not int or row["grade"] not in (0, 1, 2) or not row.get("reason"):
            raise ValueError(f"invalid grade/reason: {key}")
        grades[key], reasons[key] = row["grade"], row["reason"]
    if set(grades) != expected:
        raise ValueError(f"unjudged pool pairs: {len(expected - set(grades))}")
    runs = jsonl(run_dir / "runs.jsonl")
    queries = {q["id"]: q for q in read_json(run_dir / "queries.json")["queries"]}
    rows = []
    for run in runs:
        qid = run["query_id"]
        qgrades = {sid: g for (query_id, sid), g in grades.items() if query_id == qid}
        rows.append({"query_id": qid, "slice": queries[qid]["slice"], "arm": run["arm"],
                     **metrics(run["ranked_ids"], qgrades, manifest["k"]), "elapsed_ms": run["elapsed_ms"]})
    fields = ("precision_at_k", "strict_precision_at_k", "ndcg_at_k_pooled", "mrr_at_k", "pool_coverage_at_k", "empty", "returned")
    summary = {}
    for scope in ["all", *sorted({q["slice"] for q in queries.values()})]:
        summary[scope] = {}
        for arm in ARMS:
            group = [r for r in rows if r["arm"] == arm and (scope == "all" or r["slice"] == scope)]
            result = {f: statistics.mean(r[f] for r in group if r[f] is not None)
                      if any(r[f] is not None for r in group) else None for f in fields}
            result.update(query_count=len(group), no_positive_pool_queries=sum(r["pool_relevant"] == 0 for r in group))
            result["median_elapsed_ms"] = statistics.median(r["elapsed_ms"] for r in group)
            summary[scope][arm] = result
    gains = []
    for qid in queries:
        by_arm = {r["arm"]: r for r in rows if r["query_id"] == qid}
        gains.append(by_arm["mgkg"]["precision_at_k"] - by_arm["legacy_tags"]["precision_at_k"])
    result = {"summary": summary, "per_query": rows,
              "graph_vs_legacy_p5": {"wins": sum(g > 1e-9 for g in gains),
                                     "ties": sum(abs(g) <= 1e-9 for g in gains), "losses": sum(g < -1e-9 for g in gains)},
              "judgments_sha256": sha(args.judgments), "judge": "same assistant, original-content judgments; not independent human gold",
              "limitations": ["pooled judgments only; no full-corpus recall denominator",
                              "small development diagnostic, no untouched test set or statistical efficacy claim",
                              "snapshot annotations and candidate scene edges not fully semantically revalidated"]}
    write_json(run_dir / "scores.json", result)
    print(json.dumps({"summary": summary, "wins_ties_losses": result["graph_vs_legacy_p5"]}, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=["prepare", "score"])
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--graph", type=Path, default=ROOT / "data/index_review/2026-11-03")
    parser.add_argument("--source", type=Path, default=ROOT / "data/knowledge_index_pilot/2026-10-28-batch4-10000/sample.jsonl")
    parser.add_argument("--queries", type=Path, default=BACKEND / "data/eval/mgkg_ab_queries_v1.json")
    parser.add_argument("--displays", type=Path, default=BACKEND / "data/knowledge_index_display_zh_v01.json")
    parser.add_argument("--judgments", type=Path)
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args()
    if args.k <= 0 or args.k > 20:
        parser.error("k must be 1..20")
    if args.phase == "score" and not args.judgments:
        parser.error("score requires --judgments")
    (prepare if args.phase == "prepare" else score)(args)


if __name__ == "__main__":
    main()

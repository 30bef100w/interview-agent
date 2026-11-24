#!/usr/bin/env python3
"""Attribute frozen retrieval failures without overwriting runs or treating unjudged as negative.

Reviewed anchors are a diagnostic intervention, not an unbiased performance result.
No production changes, source edits, new relevance labels, or model API calls.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path

import eval_mgkg_ab as base


def known_counts(ids, grades):
    """Unjudged results stay explicitly unknown, never silently grade zero."""
    ids = list(ids)
    return {
        "count": len(ids),
        "judged": sum(sid in grades for sid in ids),
        "unjudged": sum(sid not in grades for sid in ids),
        "known_direct": sum(grades.get(sid) == 2 for sid in ids),
        "known_related": sum(grades.get(sid) in (1, 2) for sid in ids),
    }


def trace_diversification(scored, k):
    """Replay this experiment's company-free, no-history production selection."""
    remaining = [(score, item) for score, item in scored[:40]]
    grams, selected, penalties = set(), [], []
    while remaining and len(selected) < k:
        remaining.sort(key=lambda pair: pair[0], reverse=True)
        score, best = remaining.pop(0)
        selected.append(best["sample_id"])
        best_grams = base.kr._bigrams(best.get("question"))
        grams |= best_grams
        if best_grams:
            updated = []
            for value, item in remaining:
                overlap = len(base.kr._bigrams(item.get("question")) & grams)
                factor = 0.5 if overlap >= 3 else 1
                if factor < 1:
                    penalties.append({"after_pick": len(selected),
                                      "picked_id": best["sample_id"],
                                      "sample_id": item["sample_id"],
                                      "overlapping_bigrams": overlap,
                                      "score_before": value, "score_after": value * factor})
                updated.append((value * factor, item))
            remaining = updated
    return selected, penalties


class ReviewedAnchorIndex(base.GraphIndex):
    def __init__(self, *args, profiles, **kwargs):
        super().__init__(*args, **kwargs)
        self.profiles = profiles
        for profile in profiles.values():
            for field, kind in (("concept_anchors", "Concept"), ("scene_anchors", "Scene")):
                for nid in profile[field]:
                    if nid not in self.nodes or self.nodes[nid]["node_type"] != kind:
                        raise ValueError(f"invalid reviewed {kind} endpoint: {nid}")

    def resolve(self, query):
        profile = self.profiles[query["id"]]
        concepts, scenes = profile["concept_anchors"], profile["scene_anchors"]
        return concepts, scenes, {nid: 1 for nid in concepts + scenes}


def audit(args):
    out, run_dir = args.out, args.run
    if out.exists():
        raise ValueError("use a fresh output directory; old evaluations stay frozen")
    manifest = base.read_json(run_dir / "manifest.json")
    for name, expected in manifest["artifact_hashes"].items():
        if base.sha(run_dir / name) != expected:
            raise ValueError(f"frozen artifact changed: {name}")
    for name, expected in manifest["input_hashes"].items():
        path = Path(name) if Path(name).is_absolute() else base.ROOT / name
        if base.sha(path) != expected:
            raise ValueError(f"frozen input changed: {name}")
    if base.sha(run_dir / "judgments.jsonl") != base.read_json(run_dir / "scores.json")["judgments_sha256"]:
        raise ValueError("judgments differ from the scored frozen run")

    graph_dir = base.ROOT / "data/index_review/2026-11-03"
    nodes, edges = base.jsonl(graph_dir / "nodes.jsonl"), base.jsonl(graph_dir / "edges.jsonl")
    questions = {n["properties"]["sample_id"]: n for n in nodes if n["node_type"] == "Question"}
    source_path = base.ROOT / "data/knowledge_index_pilot/2026-10-28-batch4-10000/sample.jsonl"
    sources = [r for r in base.jsonl(source_path) if r["sample_id"] in questions]
    source_by_id = {r["sample_id"]: r for r in sources}
    bank, by_text, canonical, noise_reasons = [], {}, {}, Counter()
    for row in sources:
        sid = row["sample_id"]
        if questions[sid]["properties"].get("retrieval_status") == "needs_source_context":
            continue
        if base.kr._is_noisy(row):
            if len(row.get("roles") or []) > 3:
                noise_reasons["more_than_three_roles"] += 1
            elif len(str(row.get("question") or "").strip()) < 10:
                noise_reasons["less_than_ten_characters"] += 1
            else:
                noise_reasons["other_production_rules"] += 1
            continue
        text = base.kr._question_norm(row)
        if text not in by_text:
            by_text[text] = sid
            bank.append(row)
        canonical[sid] = by_text[text]
    if len(bank) != manifest["eligible_unique_questions"]:
        raise ValueError("eligible bank differs from frozen run")
    displays = {}
    for row in base.read_json(base.BACKEND / "data/knowledge_index_display_zh_v01.json")["nodes"]:
        nid = row["id"] if row["id"].startswith(("scene:", "facet:", "role:")) else "concept:" + row["id"]
        displays[nid] = row.get("display_name_zh", row.get("name", ""))
    profiles_file = base.read_json(args.anchors)
    profiles = {r["query_id"]: r for r in profiles_file["cases"]}
    index_args = (nodes, edges, displays, canonical, [r["sample_id"] for r in bank])
    raw, reviewed = base.GraphIndex(*index_args), ReviewedAnchorIndex(*index_args, profiles=profiles)
    queries = base.read_json(run_dir / "queries.json")["queries"]
    runs = {(r["query_id"], r["arm"]): r for r in base.jsonl(run_dir / "runs.jsonl")}
    judgments = base.jsonl(run_dir / "judgments.jsonl")
    rows, ranking_losses, scene_records = [], [], []
    for query in queries:
        qid = query["id"]
        grades = {r["sample_id"]: r["grade"] for r in judgments if r["query_id"] == qid}
        current_ids, current_diag = raw.candidates(query)
        flat_ids, _ = raw.candidates(query, flat=True)
        fixed_ids, fixed_diag = reviewed.candidates(query)
        top = runs[(qid, "mgkg")]["ranked_ids"]
        if [r["sample_id"] for r in base.retrieve([r for r in bank if r["sample_id"] in current_ids], query, 5)] != top:
            raise ValueError(f"retrieval replay differs for {qid}")
        current_direct = {sid for sid in current_ids if grades.get(sid) == 2}
        fixed_direct = {sid for sid in fixed_ids if grades.get(sid) == 2}
        top_direct = {sid for sid in top if grades.get(sid) == 2}
        row = {
            "query_id": qid, "slice": query["slice"],
            "raw_concept_anchors": current_diag["concept_anchors"],
            "reviewed_concept_anchors": profiles[qid]["concept_anchors"],
            "raw_scene_anchors": current_diag["scene_anchors"],
            "reviewed_scene_anchors": profiles[qid]["scene_anchors"],
            "known_pool": known_counts(grades, grades),
            "raw_graph_candidates": known_counts(current_ids, grades),
            "reviewed_anchor_candidates": known_counts(fixed_ids, grades),
            "flat_candidates": known_counts(flat_ids, grades),
            "graph_top5": known_counts(top, grades),
            "candidate_direct_not_selected": sorted(current_direct - top_direct),
            "known_direct_gained_by_reviewed_anchors": sorted(fixed_direct - current_direct),
            "known_direct_lost_by_reviewed_anchors": sorted(current_direct - fixed_direct),
            "graph_additions_over_flat": known_counts(current_ids - flat_ids, grades),
            "flat_candidates_dropped_by_graph_budget": sorted(flat_ids - current_ids),
            "reviewed_budget_capped": fixed_diag["budget_capped"],
        }
        rows.append(row)
        # Trace known direct misses to old keyword score/pool/diversification.
        scored = []
        if query.get("target_company"):
            raise ValueError("ranking trace assumes no company-specific pool reservation")
        boost = base.build_recall_boost_terms(query["query_text"])
        roles = set(base.resolve_target_roles(query.get("target_role", "")))
        for item in bank:
            if item["sample_id"] not in current_ids:
                continue
            score = base.kr._score_question(item, roles,
                    base.resolve_company_id(query.get("target_company", "")),
                    [s.lower() for s in query.get("skills", [])], set(query.get("scenes", [])),
                    None, boost, lane="b")
            if score >= 10:
                scored.append((score, item))
        scored.sort(key=lambda item: -item[0])
        rank = {item["sample_id"]: pos for pos, (_, item) in enumerate(scored, 1)}
        replayed_top, penalties = trace_diversification(scored, 5)
        if replayed_top != top:
            raise ValueError(f"ranking trace differs for {qid}")
        for sid in row["candidate_direct_not_selected"]:
            ranking_losses.append({"query_id": qid, "sample_id": sid,
                                   "question": source_by_id[sid]["question"],
                                   "old_score_rank": rank.get(sid),
                                   "in_old_top40_pool": rank.get(sid, 10**9) <= 40,
                                   "in_score_only_top5": rank.get(sid, 10**9) <= 5,
                                   "diversity_penalties": [p for p in penalties if p["sample_id"] == sid],
                                   "selected_top5_ids": top})
        # Measure exact-scene positive opportunity before the original filters.
        if query["slice"] == "scenario":
            for scene in profiles[qid]["scene_anchors"]:
                for edge in edges:
                    if edge["src_id"] != scene or edge["relation"] != "HAS_QUESTION":
                        continue
                    sid = edge["dst_id"].removeprefix("question:")
                    item = source_by_id[sid]
                    quarantine = questions[sid]["properties"].get("retrieval_status") == "needs_source_context"
                    noise = base.kr._is_noisy(item)
                    role_ok = not roles or bool(roles & set(item.get("roles") or []))
                    scene_records.append({"query_id": qid, "scene_id": scene, "sample_id": sid,
                            "question": item["question"], "roles": item.get("roles"),
                            "quarantine": quarantine, "noise_filter": noise, "role_gate_pass": role_ok,
                            "passes_filters": not quarantine and not noise and role_ok,
                            "old_score": base.kr._score_question(item, roles, None,
                                [s.lower() for s in query.get("skills", [])], set(query.get("scenes", [])),
                                None, boost, lane="b")})
    summary = {
        "query_count": len(rows), "judged_pairs": len(judgments),
        "noise_rule_counts": dict(noise_reasons),
        "scene_direct_records": len(scene_records),
        "scene_direct_after_noise_and_quarantine": sum(not r["quarantine"] and not r["noise_filter"] for r in scene_records),
        "scene_direct_after_role_gate": sum(r["passes_filters"] for r in scene_records),
        "known_pool_direct_pairs": sum(r["known_pool"]["known_direct"] for r in rows),
        "raw_candidates_known_direct_pairs": sum(r["raw_graph_candidates"]["known_direct"] for r in rows),
        "flat_candidates_known_direct_pairs": sum(r["flat_candidates"]["known_direct"] for r in rows),
        "graph_additional_judged_pairs": sum(r["graph_additions_over_flat"]["judged"] for r in rows),
        "graph_additional_known_direct_pairs": sum(r["graph_additions_over_flat"]["known_direct"] for r in rows),
        "graph_additional_known_related_pairs": sum(r["graph_additions_over_flat"]["known_related"] for r in rows),
        "reviewed_candidates_known_direct_pairs": sum(r["reviewed_anchor_candidates"]["known_direct"] for r in rows),
        "graph_top5_known_direct_pairs": sum(r["graph_top5"]["known_direct"] for r in rows),
        "queries_with_direct_candidate_missed_at_ranking": sum(bool(r["candidate_direct_not_selected"]) for r in rows),
        "known_direct_candidates_missed_at_ranking": len(ranking_losses),
        "flat_candidate_pairs_removed_by_graph_budget": sum(len(r["flat_candidates_dropped_by_graph_budget"]) for r in rows),
    }
    out.mkdir(parents=True)
    base.write_json(out / "summary.json", summary)
    base.write_jsonl(out / "per_query.jsonl", rows)
    base.write_jsonl(out / "ranking_losses.jsonl", ranking_losses)
    base.write_jsonl(out / "scene_filter_trace.jsonl", scene_records)
    base.write_json(out / "provenance.json", {
        "frozen_run": str(run_dir), "anchor_review": str(args.anchors),
        "anchor_review_sha256": base.sha(args.anchors), "judgments_sha256": base.sha(run_dir / "judgments.jsonl"),
        "script_sha256": base.sha(Path(__file__)), "intervention": profiles_file["purpose"],
        "limits": "same traversal budget; only entry nodes changed in the reviewed-anchor diagnostic",
        "warning": "candidate coverage counts only already judged pool pairs; unjudged stay unknown; no counterfactual P@5 claim",
    })
    print(json.dumps(summary, ensure_ascii=False, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, default=base.ROOT / "data/retrieval_ab/2026-11-03-mgkg-v2")
    parser.add_argument("--anchors", type=Path, default=base.BACKEND / "data/eval/mgkg_ab_anchor_review_v1.json")
    parser.add_argument("--out", type=Path, required=True)
    audit(parser.parse_args())


if __name__ == "__main__":
    main()

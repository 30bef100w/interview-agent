#!/usr/bin/env python3
"""Offline MG/KG mapping experiment, using only the Python standard library.

Example (run from the repository root):
    python backend/scripts/map_question_graph.py --bank /path/knowledge_base.zip \
        --knowledge --out /tmp/interview-graph-preview

No network, LLM, database or application changes. All semantic edges remain
draft candidates. Vocabulary/hierarchy rules are hand-authored pilot seeds,
NOT automatically discovered knowledge or verified question rubrics.
"""

from __future__ import annotations

import argparse
import collections
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import random
import re
from typing import Any, Iterator
import unicodedata
import zipfile


DATA = Path(__file__).resolve().parents[1] / "data"
QUESTIONS = "knowledge_base/questions_dedup.jsonl"
KNOWLEDGE = "knowledge_base/knowledge.jsonl"
CASE_LINES = {1, 1142, 4115, 4119, 4121, 4125, 30458, 36766}
ALLOWED_RELATIONS = {
    "CONTAINS_ROLE": ("RoleGroup", "Role"),
    "FOCUSES_ON": ("Role", "Concept"),
    "HAS_SUBTOPIC": ("Concept", "Concept"),
    "COVERS_TOPIC": ("Concept", "Concept"),
    "TESTS": ("Question", "Concept"),
    "MENTIONS": ("QuestionOccurrence", "Concept"),
    "APPLIES_TO": ("Question", "Role"),
    "HAS_SUBSCENE": ("Scene", "Scene"),
    "INVOLVES": ("Scene", "Concept"),
    "HAS_QUESTION": ("Scene", "Question"),
    "HAS_OCCURRENCE": ("Question", "QuestionOccurrence"),
    "FROM_DOCUMENT": ("QuestionOccurrence", "SourceDocument"),
    "HAS_CHUNK": ("SourceDocument", "SourceChunk"),
    "SUPPORTED_BY": ("QuestionOccurrence", "SourceChunk"),
    "REPORTED_AT": ("QuestionOccurrence", "Company"),
}


def normalize(value: str) -> str:
    """For label comparison only; never use on paths, source bytes or IDs."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value).strip().casefold())


def digest(prefix: str, *parts: Any) -> str:
    # JSON framing prevents separator collisions; paths and code case stay intact.
    payload = json.dumps(parts, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return f"{prefix}:{hashlib.sha256(payload.encode()).hexdigest()[:24]}"


def question_norm(text: str) -> str:
    """Conservative identity: preserve code case, C++/C# and punctuation."""
    return re.sub(r"\s+", " ", text).strip()


@contextmanager
def open_member(bank: Path, member: str):
    if bank.suffix.lower() == ".zip":
        with zipfile.ZipFile(bank) as archive:
            names = archive.namelist()
            name = member if member in names else Path(member).name
            with archive.open(name) as handle:
                yield handle
    else:
        path = bank if member == QUESTIONS else bank.with_name(Path(member).name)
        with path.open("rb") as handle:
            yield handle


def input_hash(bank: Path, member: str) -> str:
    hasher = hashlib.sha256()
    with open_member(bank, member) as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            hasher.update(block)
    return hasher.hexdigest()


def records(bank: Path, member: str) -> Iterator[tuple[int, dict[str, Any]]]:
    with open_member(bank, member) as handle:
        for line_no, raw in enumerate(handle, 1):
            if not raw.strip():
                continue
            try:
                value = json.loads(raw.decode("utf-8-sig"))
            except (ValueError, UnicodeError) as exc:
                raise ValueError(f"{member}:{line_no}: invalid JSONL") from exc
            if not isinstance(value, dict):
                raise ValueError(f"{member}:{line_no}: expected an object")
            yield line_no, value


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def aliases(items: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    # Config keywords are hints, NOT synonyms (e.g. Redis is not an alias of cache).
    result = {}
    for item in items:
        for value in (item["id"], item["name"]):
            key = normalize(value)
            if key in result and result[key]["id"] != item["id"]:
                raise ValueError(f"Ambiguous label: {value}")
            result[key] = item
    return result


def quote(text: str, start: int = 0, length: int = 180) -> str:
    return text[max(0, start - 45):start + length].replace("\n", " ")


class Matcher:
    def __init__(self, concepts: list[dict[str, Any]]):
        self.concepts = concepts
        self.patterns = {}
        for concept in concepts:
            patterns = []
            for alias in concept.get("aliases", []):
                term = normalize(alias)
                pattern = re.escape(term)
                # Chinese-adjacent Latin terms are allowed; embedded English
                # words are not: Lua != evaluation, RAG != storage/fragment.
                if term and re.match(r"[a-z0-9_]", term[0]):
                    pattern = r"(?<![a-z0-9_])" + pattern
                if term and re.match(r"[a-z0-9_]", term[-1]):
                    pattern += r"(?![a-z0-9_])"
                patterns.append((alias, re.compile(pattern)))
            self.patterns[concept["id"]] = patterns

    def match(self, text: str) -> dict[str, dict[str, str]]:
        normalized = normalize(text)
        found = {}
        for concept in self.concepts:
            for alias, pattern in self.patterns[concept["id"]]:
                match = pattern.search(normalized)
                if match:
                    found[concept["id"]] = {
                        "matched_alias": alias,
                        "normalized_excerpt": quote(normalized, match.start()),
                    }
                    break
        for concept in self.concepts:
            required = concept.get("all_of", [])
            if required and all(key in found for key in required):
                found[concept["id"]] = {
                    "matched_alias": " + ".join(required),
                    "normalized_excerpt": " | ".join(found[key]["normalized_excerpt"] for key in required),
                }
        return found


class Graph:
    def __init__(self):
        self.nodes: dict[str, dict[str, Any]] = {}
        self.edges: dict[str, dict[str, Any]] = {}
        self.evidence_seen: dict[str, set[str]] = collections.defaultdict(set)

    def node(self, node_id: str, kind: str, name: str, **properties: Any) -> str:
        if node_id not in self.nodes:
            state = properties.pop("state", "active")
            self.nodes[node_id] = {
                "id": node_id, "node_type": kind, "canonical_key": node_id,
                "name": name, "properties": properties,
                "state": state, "schema_version": 1,
            }
        elif self.nodes[node_id]["node_type"] != kind:
            raise ValueError(f"Node type collision: {node_id}")
        return node_id

    def edge(self, src: str, relation: str, dst: str, evidence: dict[str, Any], *, structural: bool = False):
        allowed = ALLOWED_RELATIONS.get(relation)
        if not allowed or (self.nodes[src]["node_type"], self.nodes[dst]["node_type"]) != allowed:
            raise ValueError(f"Invalid relation: {src} -{relation}-> {dst}")
        edge_id = digest("edge", src, relation, dst)
        if edge_id not in self.edges:
            self.edges[edge_id] = {
                "id": edge_id, "src_id": src, "relation": relation, "dst_id": dst,
                "properties": {"evidence_refs": []},
                "state": "active" if structural else "draft", "schema_version": 1,
            }
        ref = {"review_status": "not_applicable" if structural else "unreviewed", **evidence}
        marker = json.dumps(ref, ensure_ascii=False, sort_keys=True)
        if marker not in self.evidence_seen[edge_id]:
            self.evidence_seen[edge_id].add(marker)
            self.edges[edge_id]["properties"]["evidence_refs"].append(ref)

    def check(self) -> dict[str, int]:
        for relation in ("HAS_SUBTOPIC", "HAS_SUBSCENE"):
            adjacency: dict[str, list[str]] = collections.defaultdict(list)
            for edge in self.edges.values():
                if edge["relation"] == relation:
                    adjacency[edge["src_id"]].append(edge["dst_id"])
            colors: dict[str, int] = {}

            def visit(node_id: str):
                if colors.get(node_id) == 1:
                    raise ValueError(f"Cycle in {relation}: {node_id}")
                if colors.get(node_id) == 2:
                    return
                colors[node_id] = 1
                for child in adjacency.get(node_id, []):
                    visit(child)
                colors[node_id] = 2

            for node_id in list(adjacency):
                visit(node_id)
        return {"dangling_edges": 0, "invalid_relation_types": 0, "hierarchy_cycles": 0}


def seed_graph(graph: Graph, config_dir: Path) -> tuple[dict[str, Any], dict, dict]:
    scenes = load_json(config_dir / "project_scenes.json")
    roles = load_json(config_dir / "job_roles.json")
    seed = load_json(config_dir / "graph_mapping_seed.json")
    config_ref = {"basis": "config", "locator": "backend/data/graph_mapping_seed.json"}
    for item in scenes["business_scenes"]:
        graph.node(f"scene:business:{item['id']}", "Scene", item["name"], scene_kind="business",
                   keyword_hints=item.get("keywords", []), origin="existing_config")
    for item in scenes["tech_scenes"]:
        graph.node(f"concept:{item['id']}", "Concept", item["name"], concept_kind="umbrella",
                   keyword_hints=item.get("keywords", []), origin="existing_config")
    for group_name, role_ids in roles["categories"].items():
        group_id = graph.node(digest("role_group", group_name), "RoleGroup", group_name)
        for role_id in role_ids:
            rid = graph.node(f"role:{role_id}", "Role", roles["roles"][role_id]["name"])
            graph.edge(group_id, "CONTAINS_ROLE", rid,
                       {"basis": "config", "locator": "backend/data/job_roles.json"}, structural=True)
    for item in seed["concepts"]:
        graph.node(f"concept:{item['id']}", "Concept", item["name"], concept_kind=item["kind"],
                   aliases=item.get("aliases", []), origin="hand_authored_pilot_seed", state="draft")
    for src, relation, dst in seed["relations"]:
        graph.edge(f"concept:{src}", relation, f"concept:{dst}", {**config_ref, "basis": "curated_seed"})
    for role_id, concepts in seed.get("role_focus", {}).items():
        for concept in concepts:
            graph.edge(f"role:{role_id}", "FOCUSES_ON", f"concept:{concept}", {**config_ref, "basis": "curated_seed"})
    for scene in seed["project_templates"]:
        template_id = graph.node(f"scene:project_template:{scene['id']}", "Scene", scene["name"],
                                 scene_kind="project_template", origin="hand_authored_pilot_seed", state="draft")
        family_id = graph.node(f"scene:project_family:{scene['family_id']}", "Scene", scene["family_name"],
                               scene_kind="project_family", origin="hand_authored_pilot_seed", state="draft")
        graph.edge(f"scene:business:{scene['business_id']}", "HAS_SUBSCENE", family_id, {**config_ref, "basis": "curated_seed"})
        graph.edge(family_id, "HAS_SUBSCENE", template_id, {**config_ref, "basis": "curated_seed"})
    return seed, aliases(scenes["business_scenes"]), aliases(scenes["tech_scenes"])


def source_document(graph: Graph, row: dict[str, Any], snapshot: str) -> str:
    repo = row.get("source_repo") or ""
    path = row.get("source_file") or ""
    # Prefer repository+path so chunks without URL join the same document.
    identity = [repo, path] if path else [repo, row.get("source_url") or snapshot]
    node_id = graph.node(digest("document", *identity), "SourceDocument", path or row.get("source_url") or "unknown",
                         source_repo=repo, source_file=path, source_urls=[], snapshot_keys=[])
    props = graph.nodes[node_id]["properties"]
    for key, value in (("source_urls", row.get("source_url")), ("snapshot_keys", snapshot)):
        if value and value not in props[key]:
            props[key].append(value)
    return node_id


def tag_values(row: dict[str, Any], key: str, locator: str) -> list[str]:
    values = row.get(key) or []
    if not isinstance(values, list) or any(not isinstance(value, str) for value in values):
        raise ValueError(f"{locator}: {key} must be a string array")
    return values


def map_bank(bank: Path, knowledge: bool, out_dir: Path, max_questions: int | None = None,
             config_dir: Path = DATA) -> dict[str, Any]:
    if max_questions is not None and max_questions <= 0:
        raise ValueError("max_questions must be positive")
    outputs = ("nodes.jsonl", "edges.jsonl", "mapping_report.json", "case_studies.json", "review_sample.jsonl")
    if any((out_dir / name).exists() for name in outputs):
        raise FileExistsError("Output artifacts already exist; use a fresh --out directory")
    input_files = {QUESTIONS: input_hash(bank, QUESTIONS)}
    if knowledge:
        input_files[KNOWLEDGE] = input_hash(bank, KNOWLEDGE)
    graph = Graph()
    seed, business_aliases, tech_aliases = seed_graph(graph, config_dir)
    matcher = Matcher(seed["concepts"])
    company_aliases = aliases(load_json(config_dir / "companies.json")["companies"])
    stats = collections.Counter()
    counters: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    for key in ("unknown_business_tags", "unknown_technical_tags", "unknown_role_tags", "company_values_not_promoted"):
        counters[key]
    documents: dict[str, list[tuple[str, str]]] = collections.defaultdict(list)
    text_scopes: dict[str, set[str]] = collections.defaultdict(set)
    question_ids: set[str] = set()
    used_tech: set[str] = set()
    cases = []
    review_sample: list[dict[str, Any]] = []
    rng = random.Random(20261028)
    snapshot = input_files[QUESTIONS]

    for line_no, row in records(bank, QUESTIONS):
        if max_questions is not None and stats["question_records"] >= max_questions:
            break
        stats["question_records"] += 1
        locator = f"{QUESTIONS}:{line_no}"
        question, answer = row.get("question") or "", row.get("answer") or ""
        if not isinstance(question, str) or not isinstance(answer, str):
            raise ValueError(f"{locator}: question/answer must be strings or null")
        document_id = source_document(graph, row, snapshot)
        occurrence_id = graph.node(digest("occurrence", snapshot, locator), "QuestionOccurrence", question,
                                   raw_record=row, raw_question=question, raw_answer=answer,
                                   locator=locator, snapshot_key=snapshot)
        text_key = question_norm(question)
        # Same wording in different source documents is not automatically the
        # same contextual question. Cross-source duplicates are reported only.
        qid = digest("question", document_id, text_key) if text_key else digest("question", occurrence_id)
        if text_key:
            text_scopes[text_key].add(document_id)
        else:
            stats["empty_question_records"] += 1
        graph.node(qid, "Question", question, display_text=question, document_scope_id=document_id,
                   context_requirement="source_context_required" if len(question.strip()) < 24 else "unresolved",
                   identity_policy="exact_text_within_document_prototype")
        question_ids.add(qid)
        documents[document_id].append((normalize(question), occurrence_id))
        ref = {"locator": locator, "occurrence_id": occurrence_id, "snapshot_key": snapshot}
        graph.edge(qid, "HAS_OCCURRENCE", occurrence_id, {**ref, "basis": "source_record"}, structural=True)
        graph.edge(occurrence_id, "FROM_DOCUMENT", document_id, {**ref, "basis": "source_record"}, structural=True)
        if not answer.strip():
            stats["empty_answers"] += 1

        business = tag_values(row, "business_scene", locator)
        technical = tag_values(row, "tech_scene", locator)
        if not business and not technical:
            stats["records_without_any_scene_tag"] += 1
        if not technical:
            stats["records_without_technical_tags"] += 1
        scene_refs = []
        concept_refs = []
        for value in business:
            counters["raw_business_scene_counts"][value] += 1
            item = business_aliases.get(normalize(value))
            if item:
                sid = f"scene:business:{item['id']}"
                scene_ref = {**ref, "basis": "legacy_tag", "raw_tag": value}
                graph.edge(sid, "HAS_QUESTION", qid, scene_ref)
                scene_refs.append((sid, scene_ref))
            else:
                counters["unknown_business_tags"][value] += 1
        for value in technical:
            counters["raw_technical_scene_counts"][value] += 1
            item = tech_aliases.get(normalize(value))
            if item:
                cid = f"concept:{item['id']}"
                used_tech.add(cid)
                concept_ref = {**ref, "basis": "legacy_tag", "raw_tag": value}
                graph.edge(qid, "TESTS", cid, concept_ref)
                concept_refs.append((cid, concept_ref))
            else:
                counters["unknown_technical_tags"][value] += 1

        question_hits, answer_hits = matcher.match(question), matcher.match(answer)
        for field, hits in (("question", question_hits), ("answer", answer_hits)):
            for key, hit in hits.items():
                cid = f"concept:{key}"
                match_ref = {**ref, **hit, "basis": f"keyword_{field}", "field": field}
                if field == "question":
                    graph.edge(qid, "TESTS", cid, match_ref)
                else:
                    graph.edge(occurrence_id, "MENTIONS", cid, match_ref)
                concept_refs.append((cid, match_ref))
                counters[f"fine_concept_{field}_hits"][key] += 1
        # Preserve a measurable record of substring false-positive prevention.
        normalized_scan = normalize(question + " " + answer)
        for concept in seed["concepts"]:
            if concept["id"] not in question_hits and concept["id"] not in answer_hits:
                if any(normalize(alias) in normalized_scan for alias in concept["aliases"]):
                    counters["substring_matches_rejected_by_boundaries"][concept["id"]] += 1
        if question_hits:
            stats["records_with_fine_question_candidates"] += 1
        if not technical and question_hits:
            stats["untagged_records_with_fine_question_candidates"] += 1
        if not technical and not question_hits:
            stats["records_still_without_technical_test_candidates"] += 1

        for scene in seed["project_templates"]:
            sid = f"scene:project_template:{scene['id']}"
            source_match = any(row.get("source_repo") == doc["source_repo"] and row.get("source_file") == doc["source_file"]
                               for doc in scene["source_documents"])
            explicit = any(alias in question for alias in scene["aliases"])
            # Mentioning a project only in an answer does not establish that
            # this is a project-specific question.
            if source_match or explicit:
                basis = "explicit_question" if explicit else "source_context"
                scene_ref = {**ref, "basis": basis,
                             "source_document_id": document_id,
                             "quote": quote(question) if explicit else f"{row.get('source_repo')}/{row.get('source_file')}"}
                graph.edge(sid, "HAS_QUESTION", qid, scene_ref)
                scene_refs.append((sid, scene_ref))
                counters["project_scene_records_by_basis"][basis] += 1
            elif any(alias in answer for alias in scene["aliases"]):
                stats["answer_only_project_mentions_not_promoted"] += 1

        for sid, scene_ref in scene_refs:
            for cid, concept_ref in concept_refs:
                # A co-occurrence is auditable evidence for an INVOLVES
                # candidate, not proof of a project's architecture.
                graph.edge(sid, "INVOLVES", cid, {
                    **ref, "basis": "scene_concept_cooccurrence",
                    "scene_basis": scene_ref["basis"], "concept_basis": concept_ref["basis"],
                    "concept_evidence": concept_ref,
                })
        for role in tag_values(row, "roles", locator):
            if f"role:{role}" in graph.nodes:
                graph.edge(qid, "APPLIES_TO", f"role:{role}", {**ref, "basis": "legacy_tag", "raw_tag": role})
            else:
                counters["unknown_role_tags"][role] += 1
        raw_company = normalize(str(row.get("company") or ""))
        company = company_aliases.get(raw_company)
        if company and company["id"] not in {"coupang", "xiaozhuang"}:
            cid = graph.node(f"company:{company['id']}", "Company", company["name"], company_key=company["id"])
            graph.edge(occurrence_id, "REPORTED_AT", cid, {**ref, "basis": "legacy_tag", "raw_company": row["company"]})
        elif raw_company:
            counters["company_values_not_promoted"][raw_company] += 1

        case = {"locator": locator, "question_id": qid, "occurrence_id": occurrence_id,
                "question": question, "original_business_tags": business, "original_technical_tags": technical,
                "question_concept_candidates": sorted(question_hits), "answer_mentions": sorted(answer_hits),
                "scene_candidates": sorted({sid for sid, _ in scene_refs}),
                "source_repo": row.get("source_repo"), "source_file": row.get("source_file")}
        if line_no in CASE_LINES:
            cases.append(case)
        if len(review_sample) < 100:
            review_sample.append(case)
        else:
            index = rng.randrange(stats["question_records"])
            if index < 100:
                review_sample[index] = case

    if knowledge:
        legacy_ids = collections.Counter()
        for line_no, row in records(bank, KNOWLEDGE):
            stats["knowledge_records"] += 1
            content = row.get("content") or ""
            if not isinstance(content, str):
                raise ValueError(f"{KNOWLEDGE}:{line_no}: content must be a string")
            chunk_snapshot = input_files[KNOWLEDGE]
            document_id = source_document(graph, row, chunk_snapshot)
            chunk_id = graph.node(digest("chunk", chunk_snapshot, line_no), "SourceChunk", row.get("title") or row.get("source_file") or "",
                                  content=content, raw_record=row, legacy_id=row.get("id"),
                                  locator=f"{KNOWLEDGE}:{line_no}", snapshot_key=chunk_snapshot)
            ref = {"basis": "source_record", "locator": f"{KNOWLEDGE}:{line_no}", "snapshot_key": chunk_snapshot}
            graph.edge(document_id, "HAS_CHUNK", chunk_id, ref, structural=True)
            legacy_ids[str(row.get("id"))] += 1
            normalized_content = normalize(content)
            for text_key, occurrence_id in documents.get(document_id, []):
                if len(text_key) >= 12:
                    pos = normalized_content.find(text_key)
                    if pos >= 0:
                        # Presence of the whole question supports its location,
                        # not the correctness/completeness of its answer.
                        graph.edge(occurrence_id, "SUPPORTED_BY", chunk_id, {
                            **ref, "basis": "exact_text_in_chunk", "occurrence_id": occurrence_id,
                            "normalized_excerpt": quote(normalized_content, pos),
                        })
        stats["unique_legacy_chunk_ids"] = len(legacy_ids)
        stats["reused_legacy_chunk_id_groups"] = sum(count > 1 for count in legacy_ids.values())

    checks = graph.check()
    technical_config = load_json(config_dir / "project_scenes.json")["tech_scenes"]
    report = {
        "schema_version": 2, "input": str(bank), "input_sha256": input_files,
        "seed_sha256": hashlib.sha256((config_dir / "graph_mapping_seed.json").read_bytes()).hexdigest(),
        "knowledge_mapped": knowledge, "question_limit": max_questions,
        "identity_policy": "exact question text within source document; no automatic cross-document merge",
        **dict(stats),
        "unique_questions": len(question_ids),
        "within_document_merged_records": stats["question_records"] - len(question_ids),
        "distinct_exact_texts": len(text_scopes),
        "exact_text_duplicate_records": stats["question_records"] - stats["empty_question_records"] - len(text_scopes),
        "same_text_cross_document_groups": sum(len(scopes) > 1 for scopes in text_scopes.values()),
        "nodes_by_type": dict(collections.Counter(n["node_type"] for n in graph.nodes.values())),
        "edges_by_relation": dict(collections.Counter(e["relation"] for e in graph.edges.values())),
        "semantic_edge_state": "draft/unreviewed, no claims of semantic precision or recall",
        "vocabulary_source": "existing broad concepts plus hand-authored Redis/Agent/RAG pilot concepts; not an automatically discovered ontology",
        "pilot_seed_concept_count": len(seed["concepts"]),
        "unused_config_technical_concepts": [item["id"] for item in technical_config if f"concept:{item['id']}" not in used_tech],
        "graph_checks": checks,
        **{key: dict(value.most_common()) for key, value in sorted(counters.items())},
    }
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, values in (("nodes.jsonl", sorted(graph.nodes.values(), key=lambda item: item["id"])),
                         ("edges.jsonl", sorted(graph.edges.values(), key=lambda item: item["id"])),
                         ("review_sample.jsonl", sorted(review_sample, key=lambda item: item["locator"]))):
        with (out_dir / name).open("w", encoding="utf-8") as handle:
            for value in values:
                handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
    for name, value in (("mapping_report.json", report), ("case_studies.json", cases)):
        with (out_dir / name).open("w", encoding="utf-8") as handle:
            json.dump(value, handle, ensure_ascii=False, indent=2, sort_keys=True)
            handle.write("\n")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", type=Path, default=DATA / "knowledge_base/questions_dedup.jsonl")
    parser.add_argument("--knowledge", action="store_true", help="also map knowledge.jsonl (ZIP or sibling file)")
    parser.add_argument("--out", type=Path, required=True, help="fresh output directory, existing artifacts are not overwritten")
    parser.add_argument("--max-questions", type=int)
    args = parser.parse_args()
    report = map_bank(args.bank, args.knowledge, args.out, args.max_questions)
    print(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

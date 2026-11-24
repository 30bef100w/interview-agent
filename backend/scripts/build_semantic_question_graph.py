#!/usr/bin/env python3
"""Build an offline MG/KG pilot from model-reviewed semantic annotations.

The annotation is the only source of TESTS edges.  Scripts in this file only
validate, materialize and analyse those decisions; they do not infer a topic
from question text.  Existing ontology IDs become active concepts, while
``proposed.*`` IDs stay draft until ontology review.
"""

from __future__ import annotations

import argparse
import collections
import hashlib
import json
from pathlib import Path
from typing import Any, Iterable
import unicodedata


BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
DATA = BACKEND / "data"
DEFAULT_BATCH = ROOT / "data/knowledge_index_pilot/2026-10-28-batch4-10000"
DEFAULT_NORMALIZATION = DATA / "semantic_concept_normalization_v01.json"
FACET_PREFIXES = {
    "career", "interview", "communication", "product", "logic", "user",
    "information", "project",
}
ALLOWED_RELATIONS = {
    "CONTAINS_ROLE": ("RoleGroup", "Role"),
    "HAS_SUBTOPIC": ("Concept", "Concept"),
    "COVERS_TOPIC": ("Concept", "Concept"),
    "TESTS": ("Question", "Concept"),
    "EVALUATES": ("Question", "InterviewFacet"),
    "APPLIES_TO": ("Question", "Role"),
    "HAS_QUESTION": ("Scene", "Question"),
    "INVOLVES": ("Scene", "Concept"),
    "HAS_OCCURRENCE": ("Question", "QuestionOccurrence"),
    "FROM_DOCUMENT": ("QuestionOccurrence", "SourceDocument"),
}


def read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def jsonl(path: Path) -> Iterable[tuple[int, dict[str, Any]]]:
    with path.open(encoding="utf-8-sig") as handle:
        for line_no, line in enumerate(handle, 1):
            if line.strip():
                value = json.loads(line)
                if not isinstance(value, dict):
                    raise ValueError(f"{path}:{line_no}: expected an object")
                yield line_no, value


def digest(prefix: str, *parts: Any) -> str:
    raw = json.dumps(parts, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    return f"{prefix}:{hashlib.sha256(raw.encode()).hexdigest()[:24]}"


def confidence_level(value: Any) -> str:
    if isinstance(value, str) and value in {"H", "M", "L"}:
        return value
    if isinstance(value, (int, float)):
        return "H" if value >= 0.85 else "M" if value >= 0.6 else "L"
    raise ValueError(f"invalid confidence: {value!r}")


def candidate_name(identifier: str) -> str:
    return identifier.removeprefix("proposed.").replace("_", " ").replace(".", " / ")


def normalize_label(value: str) -> str:
    return unicodedata.normalize("NFKC", value).strip().casefold()


class Graph:
    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, Any]] = {}
        self.edges: dict[str, dict[str, Any]] = {}
        self._evidence: dict[str, set[str]] = collections.defaultdict(set)

    def node(self, node_id: str, node_type: str, name: str, *, state: str = "active", **props: Any) -> str:
        old = self.nodes.get(node_id)
        if old and old["node_type"] != node_type:
            raise ValueError(f"node type collision: {node_id}")
        if not old:
            self.nodes[node_id] = {
                "id": node_id, "node_type": node_type, "canonical_key": node_id,
                "name": name, "state": state, "schema_version": 1, "properties": props,
            }
        return node_id

    def edge(self, src: str, relation: str, dst: str, evidence: dict[str, Any], *, state: str = "draft") -> str:
        expected = ALLOWED_RELATIONS.get(relation)
        actual = (self.nodes[src]["node_type"], self.nodes[dst]["node_type"])
        if expected != actual:
            raise ValueError(f"invalid relation {src} -{relation}-> {dst}: {actual}")
        edge_id = digest("edge", src, relation, dst)
        if edge_id not in self.edges:
            self.edges[edge_id] = {
                "id": edge_id, "src_id": src, "relation": relation, "dst_id": dst,
                "state": state, "schema_version": 1,
                "properties": {"evidence_refs": []},
            }
        marker = json.dumps(evidence, ensure_ascii=False, sort_keys=True)
        if marker not in self._evidence[edge_id]:
            self._evidence[edge_id].add(marker)
            self.edges[edge_id]["properties"]["evidence_refs"].append(evidence)
        return edge_id

    def check(self) -> dict[str, int]:
        for edge in self.edges.values():
            if edge["src_id"] not in self.nodes or edge["dst_id"] not in self.nodes:
                raise ValueError(f"dangling edge: {edge['id']}")
        adjacency: dict[str, list[str]] = collections.defaultdict(list)
        for edge in self.edges.values():
            if edge["relation"] == "HAS_SUBTOPIC":
                adjacency[edge["src_id"]].append(edge["dst_id"])
        colors: dict[str, int] = {}

        def visit(node_id: str) -> None:
            if colors.get(node_id) == 1:
                raise ValueError(f"cycle in HAS_SUBTOPIC at {node_id}")
            if colors.get(node_id) == 2:
                return
            colors[node_id] = 1
            for child in adjacency.get(node_id, []):
                visit(child)
            colors[node_id] = 2

        for node_id in adjacency:
            visit(node_id)
        return {"dangling_edges": 0, "invalid_relation_types": 0, "hierarchy_cycles": 0}


def load_ontology(config_dir: Path) -> tuple[dict[str, dict[str, Any]], list[dict[str, Any]]]:
    base = read_json(config_dir / "knowledge_index_v01.json")
    delta = read_json(config_dir / "knowledge_index_v02_delta.json")
    concepts: dict[str, dict[str, Any]] = {}
    for value in [*base["nodes"], *delta["nodes_to_add"]]:
        if value["id"] in concepts:
            raise ValueError(f"duplicate ontology ID: {value['id']}")
        concepts[value["id"]] = value
    links = [*base.get("cross_links", []), *delta.get("cross_links_to_add", [])]
    return concepts, links


def load_annotations(batch: Path) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for path in sorted((batch / "semantic_batches").glob("*.jsonl")):
        for line_no, row in jsonl(path):
            item = {
                "sample_id": row["sample_id"], "existing": row.get("tests", []),
                "proposed": row.get("proposed", []),
                "confidence": confidence_level(row.get("confidence")),
                "locator": f"{path.name}:{line_no}",
            }
            if item["sample_id"] in result:
                raise ValueError(f"duplicate annotation: {item['sample_id']}")
            result[item["sample_id"]] = item
    for path in sorted((batch / "semantic_compact").glob("*.tsv")):
        with path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                fields = line.rstrip("\n").split("\t")
                if len(fields) != 4:
                    raise ValueError(f"{path}:{line_no}: expected four TSV fields")
                sample_id, existing, proposed, confidence = fields
                item = {
                    "sample_id": sample_id,
                    "existing": [x for x in existing.split(",") if x],
                    "proposed": [x for x in proposed.split(",") if x],
                    "confidence": confidence_level(confidence),
                    "locator": f"{path.name}:{line_no}",
                }
                if sample_id in result:
                    raise ValueError(f"duplicate annotation: {sample_id}")
                result[sample_id] = item
    return result


def proposed_parent(identifier: str, ontology: dict[str, dict[str, Any]]) -> str | None:
    parts = identifier.removeprefix("proposed.").split(".")
    for size in range(len(parts) - 1, 0, -1):
        key = ".".join(parts[:size])
        if key in ontology:
            return key
    return None


def load_normalization(path: Path, ontology: dict[str, dict[str, Any]]) -> dict[str, Any]:
    config = read_json(path)
    aliases = config.get("aliases", {})
    parents = config.get("parents", {})
    names = config.get("names", {})
    if not isinstance(aliases, dict) or not isinstance(parents, dict) or not isinstance(names, dict):
        raise ValueError("normalization aliases, parents and names must be objects")
    for source, target in aliases.items():
        if not source.startswith("proposed."):
            raise ValueError(f"normalization source must be proposed: {source}")
        if target not in ontology and not target.startswith("proposed."):
            raise ValueError(f"normalization target is neither ontology nor proposed: {target}")
    for concept_id, parent_ids in parents.items():
        if not concept_id.startswith("proposed."):
            raise ValueError(f"normalization parent key must be proposed: {concept_id}")
        if not isinstance(parent_ids, list) or not parent_ids:
            raise ValueError(f"normalization parents must be a non-empty list: {concept_id}")
        for parent_id in parent_ids:
            if parent_id not in ontology:
                raise ValueError(f"unknown normalization parent {parent_id} for {concept_id}")

    def resolve(identifier: str) -> str:
        seen: set[str] = set()
        current = identifier
        while current in aliases and aliases[current] != current:
            if current in seen:
                raise ValueError(f"normalization alias cycle at {identifier}")
            seen.add(current)
            current = aliases[current]
        return current

    for source in aliases:
        resolve(source)
    return config


def canonical_concept(identifier: str, normalization: dict[str, Any]) -> str:
    aliases = normalization.get("aliases", {})
    seen: set[str] = set()
    current = identifier
    while current in aliases and aliases[current] != current:
        if current in seen:
            raise ValueError(f"normalization alias cycle at {identifier}")
        seen.add(current)
        current = aliases[current]
    return current


def add_config_nodes(graph: Graph, config_dir: Path, ontology: dict[str, dict[str, Any]], links: list[dict[str, Any]]) -> None:
    for value in ontology.values():
        graph.node(
            f"concept:{value['id']}", "Concept", value["name"],
            concept_id=value["id"], concept_kind=value.get("kind", "topic"),
            origin="reviewed_ontology",
        )
    for value in ontology.values():
        for parent in value.get("parents", []):
            graph.edge(
                f"concept:{parent}", "HAS_SUBTOPIC", f"concept:{value['id']}",
                {"basis": "reviewed_ontology", "locator": value["id"]}, state="active",
            )
    for link in links:
        graph.edge(
            f"concept:{link['src']}", link["relation"], f"concept:{link['dst']}",
            {"basis": "reviewed_ontology_cross_link", "locator": link.get("question_lines", [])},
            state="active",
        )
    roles = read_json(config_dir / "job_roles.json")
    for group, role_ids in roles["categories"].items():
        group_id = graph.node(digest("role_group", group), "RoleGroup", group)
        for role_id in role_ids:
            graph.node(f"role:{role_id}", "Role", roles["roles"][role_id]["name"], role_id=role_id)
            graph.edge(group_id, "CONTAINS_ROLE", f"role:{role_id}", {"basis": "config"}, state="active")
    scenes = read_json(config_dir / "project_scenes.json")
    for scene in scenes["business_scenes"]:
        graph.node(f"scene:business:{scene['id']}", "Scene", scene["name"], scene_kind="business")


def semantic_components(graph: Graph) -> dict[str, Any]:
    adjacency: dict[str, set[str]] = collections.defaultdict(set)
    for edge in graph.edges.values():
        if edge["relation"] == "TESTS":
            adjacency[edge["src_id"]].add(edge["dst_id"])
            adjacency[edge["dst_id"]].add(edge["src_id"])
    seen: set[str] = set()
    components = []
    for start in adjacency:
        if start in seen:
            continue
        stack, questions, concepts = [start], 0, 0
        seen.add(start)
        while stack:
            current = stack.pop()
            if graph.nodes[current]["node_type"] == "Question":
                questions += 1
            else:
                concepts += 1
            for nxt in adjacency[current]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        components.append({"questions": questions, "concepts": concepts, "nodes": questions + concepts})
    components.sort(key=lambda x: x["nodes"], reverse=True)
    total_questions = sum(x["questions"] for x in components)
    largest = components[0] if components else {"questions": 0, "concepts": 0, "nodes": 0}
    return {
        "component_count": len(components), "largest": largest,
        "largest_question_fraction": round(largest["questions"] / total_questions, 4) if total_questions else 0,
        "top_components": components[:10],
    }


def bounded_retrieve(graph: Graph, anchor: str, budget: int = 30) -> dict[str, Any]:
    anchor_id = f"concept:{anchor}"
    children: dict[str, list[str]] = collections.defaultdict(list)
    questions: dict[str, list[str]] = collections.defaultdict(list)
    for edge in graph.edges.values():
        if edge["relation"] == "HAS_SUBTOPIC":
            children[edge["src_id"]].append(edge["dst_id"])
        elif edge["relation"] == "TESTS":
            questions[edge["dst_id"]].append(edge["src_id"])

    def descendants(root: str) -> set[str]:
        result, stack = {root}, [root]
        while stack:
            current = stack.pop()
            for child in children.get(current, []):
                if child not in result:
                    result.add(child)
                    stack.append(child)
        return result

    buckets: dict[str, list[str]] = {}
    if questions.get(anchor_id):
        buckets["__direct__"] = sorted(set(questions[anchor_id]))
    candidate_values: set[str] = set()
    for branch in sorted(children.get(anchor_id, [])):
        values = {qid for cid in descendants(branch) for qid in questions.get(cid, [])}
        if not values:
            continue
        if graph.nodes[branch]["state"] == "draft":
            candidate_values.update(values)
        else:
            buckets[branch] = sorted(values)
    if candidate_values:
        buckets["__candidate__"] = sorted(candidate_values)
    selected: list[str] = []
    positions = {key: 0 for key in buckets}
    selected_by_bucket = {key: 0 for key in buckets}
    while len(selected) < budget:
        progressed = False
        for key in buckets:
            values, pos = buckets[key], positions[key]
            while pos < len(values) and values[pos] in selected:
                pos += 1
            positions[key] = pos
            if pos < len(values):
                selected.append(values[pos])
                positions[key] += 1
                selected_by_bucket[key] += 1
                progressed = True
                if len(selected) == budget:
                    break
        if not progressed:
            break
    return {
        "anchor": anchor, "budget": budget, "returned": len(selected),
        "branch_count": len(buckets),
        "branches": {key: {"candidates": len(values), "selected": selected_by_bucket[key]} for key, values in buckets.items()},
        "question_ids": selected,
    }


def build(
    batch: Path,
    out_dir: Path,
    *,
    limit: int | None = None,
    config_dir: Path = DATA,
    normalization_path: Path | None = None,
) -> dict[str, Any]:
    output_names = ("nodes.jsonl", "edges.jsonl", "mapping_report.json", "retrieval_preview.json")
    if any((out_dir / name).exists() for name in output_names):
        raise FileExistsError("output exists; choose a fresh directory")
    ontology, links = load_ontology(config_dir)
    normalization = load_normalization(
        normalization_path or config_dir / DEFAULT_NORMALIZATION.name,
        ontology,
    )
    annotations = load_annotations(batch)
    ordered_ids = sorted(annotations, key=lambda x: int(x[1:]))
    if limit is not None:
        ordered_ids = ordered_ids[:limit]
    expected = [f"S{i:04d}" for i in range(1, len(ordered_ids) + 1)]
    if ordered_ids != expected:
        raise ValueError("annotations must be a continuous S0001..SN sequence")
    samples = {row["sample_id"]: row for _, row in jsonl(batch / "sample.jsonl") if row.get("sample_id") in set(ordered_ids)}
    if set(samples) != set(ordered_ids):
        raise ValueError("annotation/sample ID mismatch")

    graph = Graph()
    add_config_nodes(graph, config_dir, ontology, links)
    stats = collections.Counter()
    concept_questions: collections.Counter[str] = collections.Counter()
    proposed_questions: collections.Counter[str] = collections.Counter()
    raw_proposed_questions: collections.Counter[str] = collections.Counter()
    alias_occurrences: collections.Counter[str] = collections.Counter()
    facet_questions: collections.Counter[str] = collections.Counter()
    candidate_scene_questions: collections.Counter[str] = collections.Counter()
    proposed_without_parent: set[str] = set()
    scene_config = read_json(config_dir / "project_scenes.json")["business_scenes"]
    scene_aliases = {
        normalize_label(alias): item["id"]
        for item in scene_config
        for alias in (item["id"], item["name"])
    }

    for sample_id in ordered_ids:
        row, annotation = samples[sample_id], annotations[sample_id]
        question = row.get("question") or ""
        qid = graph.node(
            f"question:{sample_id}", "Question", question,
            sample_id=sample_id, source_index=row.get("source_index"), display_text=question,
        )
        doc_id = graph.node(
            digest("document", row.get("source_repo"), row.get("source_file")),
            "SourceDocument", row.get("source_file") or "unknown",
            source_repo=row.get("source_repo"), source_file=row.get("source_file"),
        )
        occurrence_id = graph.node(
            f"occurrence:{sample_id}", "QuestionOccurrence", question,
            raw_record=row, sample_id=sample_id,
        )
        evidence = {
            "basis": "model_semantic_annotation", "sample_id": sample_id,
            "annotation_locator": annotation["locator"], "confidence": annotation["confidence"],
        }
        graph.edge(qid, "HAS_OCCURRENCE", occurrence_id, {"basis": "source_record"}, state="active")
        graph.edge(occurrence_id, "FROM_DOCUMENT", doc_id, {"basis": "source_record"}, state="active")

        technical_ids: list[str] = []
        scene_ids: list[str] = []
        technical_sources: dict[str, list[str]] = collections.defaultdict(list)
        for concept_id in annotation["existing"]:
            if concept_id not in ontology:
                raise ValueError(f"{sample_id}: unknown existing concept {concept_id}")
            technical_sources[concept_id].append(concept_id)
        for candidate in annotation["proposed"]:
            if not candidate.startswith("proposed."):
                raise ValueError(f"{sample_id}: invalid proposed ID {candidate}")
            namespace = candidate.removeprefix("proposed.").split(".", 1)[0]
            if namespace == "scene":
                scene_id = f"scene:candidate:{candidate}"
                graph.node(
                    scene_id, "Scene", candidate_name(candidate), state="draft",
                    scene_kind="model_proposed", candidate_id=candidate,
                )
                graph.edge(scene_id, "HAS_QUESTION", qid, evidence)
                candidate_scene_questions[candidate] += 1
                scene_ids.append(scene_id)
                continue
            if namespace in FACET_PREFIXES:
                graph.node(f"facet:{candidate}", "InterviewFacet", candidate_name(candidate), state="draft", candidate_id=candidate)
                graph.edge(qid, "EVALUATES", f"facet:{candidate}", evidence)
                facet_questions[candidate] += 1
                continue
            raw_proposed_questions[candidate] += 1
            canonical = canonical_concept(candidate, normalization)
            if canonical != candidate:
                alias_occurrences[f"{candidate}->{canonical}"] += 1
            technical_sources[canonical].append(candidate)

        for concept_id, source_ids in technical_sources.items():
            normalized_evidence = dict(evidence)
            normalized_evidence["semantic_source_ids"] = sorted(set(source_ids))
            if concept_id in ontology:
                concept_questions[concept_id] += 1
            else:
                graph.node(
                    f"concept:{concept_id}", "Concept",
                    normalization.get("names", {}).get(concept_id, candidate_name(concept_id)),
                    state="draft", concept_id=concept_id, concept_kind="proposed",
                    origin="model_semantic_annotation_normalized",
                )
                proposed_questions[concept_id] += 1
                explicit_parents = normalization.get("parents", {}).get(concept_id, [])
                fallback_parent = proposed_parent(concept_id, ontology)
                parent_ids = explicit_parents or ([fallback_parent] if fallback_parent else [])
                if parent_ids:
                    for parent_id in parent_ids:
                        graph.edge(
                            f"concept:{parent_id}", "HAS_SUBTOPIC", f"concept:{concept_id}",
                            {"basis": "normalization_parent" if explicit_parents else "candidate_namespace_parent",
                             "candidate_id": concept_id},
                        )
                else:
                    proposed_without_parent.add(concept_id)
            graph.edge(qid, "TESTS", f"concept:{concept_id}", normalized_evidence)
            technical_ids.append(concept_id)
            stats["collapsed_duplicate_test_labels"] += max(0, len(source_ids) - 1)

        if not technical_ids:
            stats["questions_without_technical_concept"] += 1
        if annotation["confidence"] == "L":
            stats["low_confidence_questions"] += 1
        for role in row.get("roles") or []:
            role_id = f"role:{role}"
            if role_id in graph.nodes:
                graph.edge(qid, "APPLIES_TO", role_id, {"basis": "source_role_tag", "sample_id": sample_id})
            else:
                stats["unknown_role_tags"] += 1
        for raw_scene in row.get("business_scene") or []:
            canonical_scene = scene_aliases.get(normalize_label(str(raw_scene)))
            scene_id = f"scene:business:{canonical_scene}" if canonical_scene else ""
            if scene_id not in graph.nodes:
                stats["unknown_business_scene_tags"] += 1
                continue
            graph.edge(scene_id, "HAS_QUESTION", qid, {"basis": "source_business_scene_tag", "sample_id": sample_id})
            scene_ids.append(scene_id)
        for scene_id in sorted(set(scene_ids)):
            for concept_id in technical_ids:
                graph.edge(scene_id, "INVOLVES", f"concept:{concept_id}", evidence)

    checks = graph.check()
    used_existing = {key for key in concept_questions}
    report = {
        "schema_version": 1,
        "annotation_policy": "model semantic first-pass; script performs no text-to-label inference",
        "annotation_count": len(ordered_ids),
        "first_sample_id": ordered_ids[0] if ordered_ids else None,
        "last_sample_id": ordered_ids[-1] if ordered_ids else None,
        "nodes_by_type": dict(collections.Counter(x["node_type"] for x in graph.nodes.values())),
        "edges_by_relation": dict(collections.Counter(x["relation"] for x in graph.edges.values())),
        "existing_ontology_concepts": len(ontology),
        "used_existing_concepts": len(used_existing),
        "unused_existing_concepts": len(ontology) - len(used_existing),
        "proposed_technical_concepts": len(proposed_questions),
        "proposed_technical_concepts_before_normalization": len(raw_proposed_questions),
        "interview_facets": len(facet_questions),
        "candidate_scenes": len(candidate_scene_questions),
        "proposed_without_existing_parent": len(proposed_without_parent),
        "proposed_without_existing_parent_ids": sorted(proposed_without_parent),
        "questions_without_technical_concept": stats["questions_without_technical_concept"],
        "low_confidence_questions": stats["low_confidence_questions"],
        "unknown_role_tags": stats["unknown_role_tags"],
        "unknown_business_scene_tags": stats["unknown_business_scene_tags"],
        "top_existing_concepts": concept_questions.most_common(30),
        "top_proposed_concepts": proposed_questions.most_common(30),
        "normalization": {
            "version": normalization.get("normalization_version"),
            "configured_aliases": len(normalization.get("aliases", {})),
            "used_aliases": len(alias_occurrences),
            "alias_occurrences": sum(alias_occurrences.values()),
            "aliases_used": dict(sorted(alias_occurrences.items())),
            "candidate_nodes_merged": len(raw_proposed_questions) - len(proposed_questions),
            "collapsed_duplicate_test_labels": stats["collapsed_duplicate_test_labels"],
            "preserved_distinction_groups": normalization.get("preserve_distinctions", []),
        },
        "top_interview_facets": facet_questions.most_common(30),
        "top_candidate_scenes": candidate_scene_questions.most_common(30),
        "semantic_bipartite_connectivity": semantic_components(graph),
        "graph_checks": checks,
    }
    anchors = [x for x in ("redis", "cache", "mysql", "rag", "agent", "performance", "distributed") if x in ontology]
    retrieval = {anchor: bounded_retrieve(graph, anchor) for anchor in anchors}
    out_dir.mkdir(parents=True, exist_ok=True)
    for name, values in (("nodes.jsonl", graph.nodes.values()), ("edges.jsonl", graph.edges.values())):
        with (out_dir / name).open("w", encoding="utf-8") as handle:
            for value in sorted(values, key=lambda x: x["id"]):
                handle.write(json.dumps(value, ensure_ascii=False, sort_keys=True) + "\n")
    for name, value in (("mapping_report.json", report), ("retrieval_preview.json", retrieval)):
        (out_dir / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--batch", type=Path, default=DEFAULT_BATCH)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--normalization", type=Path, default=DEFAULT_NORMALIZATION)
    args = parser.parse_args()
    print(json.dumps(
        build(args.batch, args.out, limit=args.limit, normalization_path=args.normalization),
        ensure_ascii=False, indent=2, sort_keys=True,
    ))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

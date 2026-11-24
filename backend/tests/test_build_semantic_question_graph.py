"""Tests for the semantic-annotation MG/KG builder."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "scripts/build_semantic_question_graph.py"
SPEC = importlib.util.spec_from_file_location("semantic_graph_builder", SCRIPT)
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


class SemanticGraphBuilderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root / "semantic_batches").mkdir()
        (self.root / "semantic_compact").mkdir()
        samples = [
            {
                "sample_id": "S0001", "source_index": 1, "question": "Redis 如何持久化？",
                "answer": "", "roles": ["java_backend"], "business_scene": ["ecommerce"],
                "source_repo": "repo", "source_file": "one.md",
            },
            {
                "sample_id": "S0002", "source_index": 2, "question": "为什么离职？",
                "answer": "", "roles": [], "business_scene": [],
                "source_repo": "repo", "source_file": "two.md",
            },
            {
                "sample_id": "S0003", "source_index": 3, "question": "Go 的 slice 是什么？",
                "answer": "", "roles": ["go_backend"], "business_scene": [],
                "source_repo": "repo", "source_file": "three.md",
            },
        ]
        (self.root / "sample.jsonl").write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in samples), encoding="utf-8"
        )
        (self.root / "semantic_batches/0001-0001.jsonl").write_text(
            json.dumps({
                "sample_id": "S0001", "tests": ["redis.persistence"],
                "proposed": ["proposed.scene.ecommerce_order"], "confidence": 0.98,
            }, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        (self.root / "semantic_compact/0002-0003.tsv").write_text(
            "S0002\t\tproposed.career.leaving_reason\tH\n"
            "S0003\tgo\tproposed.go.slice\tH\n",
            encoding="utf-8",
        )
        (self.root / "semantic_concept_normalization_v01.json").write_text(
            json.dumps({
                "schema_version": 1,
                "normalization_version": "test.v01",
                "aliases": {
                    "proposed.java.zgc": "proposed.java.gc.zgc",
                    "proposed.jvm.zgc": "proposed.java.gc.zgc",
                    "proposed.websocket": "proposed.network.websocket",
                },
                "parents": {
                    "proposed.java.gc.zgc": ["java.gc_collectors"],
                    "proposed.network.websocket": ["network.streaming"],
                },
                "names": {
                    "proposed.java.gc.zgc": "ZGC",
                    "proposed.network.websocket": "WebSocket",
                },
                "preserve_distinctions": [[
                    "proposed.algorithm.sliding_window",
                    "proposed.rate_limit.sliding_window",
                    "proposed.tcp.sliding_window",
                ]],
            }, ensure_ascii=False),
            encoding="utf-8",
        )

    def build(self, folder="out"):
        out = self.root / folder
        report = builder.build(self.root, out)
        nodes = [json.loads(x) for x in (out / "nodes.jsonl").read_text().splitlines()]
        edges = [json.loads(x) for x in (out / "edges.jsonl").read_text().splitlines()]
        return report, nodes, edges

    def test_semantic_labels_are_materialized_without_text_inference(self):
        report, nodes, edges = self.build()
        self.assertEqual(report["annotation_count"], 3)
        tests = {(e["src_id"], e["dst_id"]) for e in edges if e["relation"] == "TESTS"}
        self.assertIn(("question:S0001", "concept:redis.persistence"), tests)
        self.assertIn(("question:S0003", "concept:proposed.go.slice"), tests)
        self.assertNotIn(("question:S0001", "concept:redis"), tests)
        self.assertTrue(any(n["id"] == "concept:proposed.go.slice" and n["state"] == "draft" for n in nodes))

    def test_nontechnical_candidates_are_routed_to_facets(self):
        report, nodes, edges = self.build("facets")
        self.assertEqual(report["questions_without_technical_concept"], 1)
        self.assertTrue(any(n["id"] == "facet:proposed.career.leaving_reason" for n in nodes))
        self.assertTrue(any(e["relation"] == "EVALUATES" and e["src_id"] == "question:S0002" for e in edges))

    def test_scene_evidence_and_candidate_parent_are_preserved(self):
        report, nodes, edges = self.build("scene")
        self.assertEqual(report["candidate_scenes"], 1)
        self.assertTrue(any(e["relation"] == "HAS_QUESTION" and e["src_id"] == "scene:business:ecommerce" for e in edges))
        self.assertTrue(any(n["id"] == "scene:candidate:proposed.scene.ecommerce_order" for n in nodes))
        self.assertTrue(any(
            e["relation"] == "INVOLVES"
            and e["src_id"] == "scene:candidate:proposed.scene.ecommerce_order"
            and e["dst_id"] == "concept:redis.persistence"
            for e in edges
        ))
        self.assertTrue(any(
            e["relation"] == "HAS_SUBTOPIC"
            and e["src_id"] == "concept:go"
            and e["dst_id"] == "concept:proposed.go.slice"
            for e in edges
        ))

    def test_duplicate_or_gapped_annotations_fail(self):
        with (self.root / "semantic_compact/0002-0003.tsv").open("a", encoding="utf-8") as handle:
            handle.write("S0001\tgo\t\tH\n")
        with self.assertRaisesRegex(ValueError, "duplicate annotation"):
            builder.build(self.root, self.root / "duplicate")

    def test_bounded_retrieval_keeps_one_global_budget(self):
        _, nodes, edges = self.build("retrieve")
        graph = builder.Graph()
        graph.nodes = {node["id"]: node for node in nodes}
        graph.edges = {edge["id"]: edge for edge in edges}
        preview = builder.bounded_retrieve(graph, "redis", budget=2)
        self.assertEqual(preview["returned"], 1)
        self.assertEqual(sum(x["selected"] for x in preview["branches"].values()), 1)

    def test_aliases_merge_to_one_canonical_node_and_parent(self):
        with (self.root / "semantic_batches/0001-0001.jsonl").open("w", encoding="utf-8") as handle:
            handle.write(json.dumps({
                "sample_id": "S0001", "tests": ["redis.persistence"],
                "proposed": ["proposed.java.zgc", "proposed.jvm.zgc"], "confidence": 0.98,
            }) + "\n")
        report, nodes, edges = self.build("aliases")
        ids = {node["id"] for node in nodes}
        self.assertIn("concept:proposed.java.gc.zgc", ids)
        self.assertNotIn("concept:proposed.java.zgc", ids)
        self.assertNotIn("concept:proposed.jvm.zgc", ids)
        tests = [e for e in edges if e["relation"] == "TESTS" and e["src_id"] == "question:S0001"]
        self.assertEqual(sum(e["dst_id"] == "concept:proposed.java.gc.zgc" for e in tests), 1)
        self.assertEqual(report["normalization"]["collapsed_duplicate_test_labels"], 1)
        self.assertTrue(any(
            e["relation"] == "HAS_SUBTOPIC"
            and e["src_id"] == "concept:java.gc_collectors"
            and e["dst_id"] == "concept:proposed.java.gc.zgc"
            for e in edges
        ))

    def test_same_tail_does_not_implicitly_merge_distinct_concepts(self):
        (self.root / "semantic_compact/0002-0003.tsv").write_text(
            "S0002\t\tproposed.algorithm.sliding_window,proposed.rate_limit.sliding_window\tH\n"
            "S0003\tgo\tproposed.tcp.sliding_window\tH\n",
            encoding="utf-8",
        )
        _, nodes, _ = self.build("same-tail")
        ids = {node["id"] for node in nodes}
        self.assertTrue({
            "concept:proposed.algorithm.sliding_window",
            "concept:proposed.rate_limit.sliding_window",
            "concept:proposed.tcp.sliding_window",
        }.issubset(ids))


if __name__ == "__main__":
    unittest.main()

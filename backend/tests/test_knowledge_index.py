"""Offline draft-index contracts; do not assert semantic annotation accuracy."""
import importlib.util
import json
from pathlib import Path
import unittest

BACKEND = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "sample_question_index", BACKEND / "scripts" / "sample_question_index.py"
)
sampler = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sampler)


class KnowledgeIndexTests(unittest.TestCase):
    def setUp(self):
        self.index = json.loads((BACKEND / "data" / "knowledge_index_v01.json").read_text())
        self.delta = json.loads((BACKEND / "data" / "knowledge_index_v02_delta.json").read_text())

    def test_nodes_and_evidence(self):
        nodes = self.index["nodes"]
        ids = {node["id"] for node in nodes}
        self.assertEqual(len(nodes), len(ids))
        for node in nodes:
            self.assertTrue(node["name"])
            self.assertNotIn(node["id"], node["parents"])
            self.assertTrue(set(node["parents"]) <= ids)
            if node.get("kind") == "navigation":
                self.assertFalse(node.get("question_lines"))
            else:
                self.assertTrue(node.get("question_lines"))
            for line in node.get("question_lines", []) + node.get("answer_lines", []):
                self.assertIsInstance(line, int)
                self.assertGreater(line, 0)

    def test_hierarchy_is_acyclic(self):
        nodes = {node["id"]: node for node in self.index["nodes"]}
        complete, visiting = set(), set()

        def visit(node_id):
            self.assertNotIn(node_id, visiting, "Hierarchy cycle")
            if node_id in complete:
                return
            visiting.add(node_id)
            for parent in nodes[node_id]["parents"]:
                visit(parent)
            visiting.remove(node_id)
            complete.add(node_id)

        for node_id in nodes:
            visit(node_id)

    def test_cross_links_reference_shared_concepts(self):
        nodes = {node["id"]: node for node in self.index["nodes"]}
        signatures = set()
        for edge in self.index["cross_links"]:
            self.assertIn(edge["src"], nodes)
            self.assertIn(edge["dst"], nodes)
            self.assertEqual(edge["relation"], "COVERS_TOPIC")
            self.assertNotEqual(nodes[edge["dst"]].get("kind"), "navigation")
            signature = (edge["src"], edge["relation"], edge["dst"])
            self.assertNotIn(signature, signatures)
            signatures.add(signature)
        self.assertIn(("mysql.index", "COVERS_TOPIC", "ds.bplus"), signatures)
        self.assertNotIn("mysql.bplus", nodes)
        self.assertEqual(self.index["status"], "draft_for_review")

    def test_sampling_is_deterministic_unique_and_bounded(self):
        rows = [{"question": f"Redis question {i}", "answer": "", "source_repo": f"r{i % 3}",
                 "category": "bagu", "tech_scene": [], "business_scene": []}
                for i in range(1300)]
        picks = sampler.select(rows)
        self.assertEqual(picks, sampler.select(rows))
        self.assertEqual(len(picks), 1000)
        self.assertEqual(len({i for i, _ in picks}), 1000)
        self.assertEqual(sum(reason == "coverage_candidate:缓存" for _, reason in picks), 55)
        self.assertEqual(sum(reason == "source_category_round_robin" for _, reason in picks), 945)
        self.assertEqual(rows[0]["question"], "Redis question 0")

    def test_second_sample_excludes_prior_indices(self):
        rows = [{"question": f"Redis question {i}", "answer": "", "source_repo": f"r{i % 3}",
                 "category": "bagu", "tech_scene": [], "business_scene": []}
                for i in range(2400)]
        first = sampler.select(rows)
        second = sampler.select(rows, {i for i, _ in first})
        self.assertEqual(len(second), 1000)
        self.assertFalse({i for i, _ in first} & {i for i, _ in second})

    def test_sampling_supports_larger_requested_count(self):
        rows = [{"question": f"Question {i}", "answer": "", "source_repo": f"r{i % 7}",
                 "category": "bagu", "tech_scene": [], "business_scene": []}
                for i in range(7000)]
        picks = sampler.select(rows, count=5000)
        self.assertEqual(len(picks), 5000)
        self.assertEqual(len({i for i, _ in picks}), 5000)

    def test_v02_delta_extends_base_without_collisions(self):
        base = {node["id"]: node for node in self.index["nodes"]}
        additions = {node["id"]: node for node in self.delta["nodes_to_add"]}
        self.assertFalse(set(base) & set(additions))
        effective = base | additions
        for node in additions.values():
            self.assertTrue(node["question_lines"])
            self.assertTrue(set(node["parents"]) <= set(effective))
        for edge in self.delta["cross_links_to_add"]:
            self.assertIn(edge["src"], effective)
            self.assertIn(edge["dst"], effective)
            self.assertEqual(edge["relation"], "COVERS_TOPIC")
        self.assertIn("cache.avalanche", additions)
        self.assertIn("redis.ha", additions)

    def test_v02_delta_hierarchy_is_acyclic(self):
        effective = {node["id"]: node for node in self.index["nodes"]}
        effective.update({node["id"]: node for node in self.delta["nodes_to_add"]})
        complete, visiting = set(), set()

        def visit(node_id):
            self.assertNotIn(node_id, visiting, "Combined v0.2 hierarchy cycle")
            if node_id in complete:
                return
            visiting.add(node_id)
            for parent in effective[node_id]["parents"]:
                visit(parent)
            visiting.remove(node_id)
            complete.add(node_id)

        for node_id in effective:
            visit(node_id)


if __name__ == "__main__":
    unittest.main()

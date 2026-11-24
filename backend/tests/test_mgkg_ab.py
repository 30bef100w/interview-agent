"""Meaningful invariants for the offline experiment, independent of result wording."""
import importlib.util
from pathlib import Path
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/eval_mgkg_ab.py"
spec = importlib.util.spec_from_file_location("mgkg_ab", SCRIPT)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def node(nid, name, kind="Concept"):
    return {"id": nid, "name": name, "node_type": kind}


def edge(src, relation, dst):
    return {"src_id": src, "relation": relation, "dst_id": dst}


class ExperimentTests(unittest.TestCase):
    def index(self, nodes, edges, ids=("S1", "S2", "S3")):
        return m.GraphIndex(nodes, edges, {}, {sid: sid for sid in ids}, ids)

    def test_technology_prefix_is_not_alias_for_every_leaf(self):
        g = self.index([node("concept:rag", "RAG"), node("concept:proposed.rag.a", "rag / advanced")],
                       [edge("concept:rag", "HAS_SUBTOPIC", "concept:proposed.rag.a")])
        anchors, _, _ = g.resolve({"query_text": "RAG", "skills": ["RAG"]})
        self.assertEqual(anchors, ["concept:rag"])

    def test_ascii_substring_does_not_match_mvcc(self):
        g = self.index([node("concept:cpp", "C / C++"), node("concept:mysql.mvcc", "MVCC")], [])
        anchors, _, _ = g.resolve({"query_text": "MVCC如何工作", "skills": ["MVCC"]})
        self.assertEqual(anchors, ["concept:mysql.mvcc"])

    def test_flat_ablation_does_not_expand_hierarchy(self):
        g = self.index([node("concept:rag", "RAG"), node("concept:rag.child", "分块")],
                       [edge("concept:rag", "HAS_SUBTOPIC", "concept:rag.child"),
                        edge("question:S1", "TESTS", "concept:rag.child")])
        q = {"query_text": "RAG", "skills": ["RAG"]}
        self.assertEqual(g.candidates(q, flat=True)[0], set())
        self.assertEqual(g.candidates(q)[0], {"S1"})

    def test_no_question_to_other_concept_or_scene_diffusion(self):
        nodes = [node("concept:one", "One"), node("concept:two", "Two"), node("scene:two", "其他项目", "Scene")]
        edges = [edge("question:S1", "TESTS", "concept:one"), edge("question:S1", "TESTS", "concept:two"),
                 edge("question:S2", "TESTS", "concept:two"), edge("scene:two", "HAS_QUESTION", "question:S1"),
                 edge("scene:two", "HAS_QUESTION", "question:S3")]
        g = self.index(nodes, edges)
        self.assertEqual(g.candidates({"query_text": "One", "skills": ["One"]})[0], {"S1"})

    def test_shared_eligibility_applies_to_every_scene_entry(self):
        g = self.index([node("scene:one", "项目甲", "Scene")],
                       [edge("scene:one", "HAS_QUESTION", "question:S1"), edge("scene:one", "HAS_QUESTION", "question:S2")],
                       ids=("S1",))
        self.assertEqual(g.candidates({"query_text": "项目甲", "scenes": ["项目甲"]})[0], {"S1"})

    def test_limits_stop_actual_traversal(self):
        nodes = [node("concept:root", "Root")]
        edges = []
        for i in range(500):
            nid = f"concept:child{i}"
            nodes.append(node(nid, f"子节点{i}"))
            edges.append(edge("concept:root", "HAS_SUBTOPIC", nid))
        g = self.index(nodes, edges)
        _, diag = g.candidates({"query_text": "Root", "skills": ["Root"]})
        self.assertLessEqual(diag["visited_concepts"], 1 + m.LIMITS["branches"])
        self.assertLessEqual(diag["expanded_edges"], m.LIMITS["edges"])

    def test_missing_slots_and_mrr_are_scored_at_cutoff(self):
        values = m.metrics(["a"], {"a": 2, "b": 1}, 5)
        self.assertEqual(values["precision_at_k"], 0.2)
        self.assertEqual(values["mrr_at_k"], 1)
        self.assertEqual(m.metrics([], {"a": 2}, 5)["precision_at_k"], 0)
        self.assertIsNone(m.metrics(["a"], {"a": 0}, 5)["ndcg_at_k_pooled"])


if __name__ == "__main__":
    unittest.main()

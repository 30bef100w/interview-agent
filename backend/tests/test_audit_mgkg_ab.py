"""Check attribution boundaries without requiring the local private question corpus."""
import importlib.util
from pathlib import Path
import sys
import unittest

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("mgkg_audit", SCRIPTS / "audit_mgkg_ab.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class AuditTests(unittest.TestCase):
    def test_unjudged_stays_unknown(self):
        result = m.known_counts(["direct", "bad", "unknown"], {"direct": 2, "bad": 0})
        self.assertEqual(result, dict(count=3, judged=2, unjudged=1,
                                     known_direct=1, known_related=1))

    def test_reviewed_anchor_rejects_wrong_node_kind(self):
        with self.assertRaisesRegex(ValueError, "invalid reviewed Concept"):
            m.ReviewedAnchorIndex([{"id": "scene:x", "name": "项目", "node_type": "Scene"}],
                                 [], {}, {}, [], profiles={"q": {
                                     "concept_anchors": ["scene:x"], "scene_anchors": []}})

    def test_lexical_diversity_can_displace_second_highest_score(self):
        scored = [(100, {"sample_id": "a", "question": "长期记忆如何更新？"}),
                  (90, {"sample_id": "b", "question": "长期记忆如何去重？"}),
                  (60, {"sample_id": "c", "question": "数据库索引"})]
        selected, penalties = m.trace_diversification(scored, 2)
        self.assertEqual(selected, ["a", "c"])
        self.assertEqual(penalties[0]["sample_id"], "b")
        self.assertEqual(penalties[0]["score_after"], 45)


if __name__ == "__main__":
    unittest.main()

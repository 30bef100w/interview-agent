"""Offline contract tests; run with unittest or pytest from root/backend."""

import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/map_question_graph.py"
SPEC = importlib.util.spec_from_file_location("map_question_graph_preview", SCRIPT)
mapper = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mapper)


def record(question="什么是缓存穿透，怎么解决？", **changes):
    return {"question": question, "answer": "", "category": "bagu", "company": None,
            "roles": ["java_backend"], "business_scene": [], "tech_scene": [],
            "source_repo": "example", "source_file": "README.md", "source_batch": "github", **changes}


class GraphMappingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def run_mapping(self, rows, *, chunks=None, zip_input=False, output="out", limit=None):
        question_bytes = ("\n".join(json.dumps(row, ensure_ascii=False) for row in rows) + "\n").encode()
        chunk_bytes = ("\n".join(json.dumps(row, ensure_ascii=False) for row in chunks or []) + "\n").encode()
        bank = self.root / ("bank.zip" if zip_input else "questions.jsonl")
        if zip_input:
            with zipfile.ZipFile(bank, "w") as archive:
                archive.writestr(mapper.QUESTIONS, question_bytes)
                if chunks is not None:
                    archive.writestr(mapper.KNOWLEDGE, chunk_bytes)
        else:
            bank.write_bytes(question_bytes)
            if chunks is not None:
                bank.with_name("knowledge.jsonl").write_bytes(chunk_bytes)
        before = hashlib.sha256(bank.read_bytes()).hexdigest()
        folder = self.root / output
        report = mapper.map_bank(bank, chunks is not None, folder, limit)
        self.assertEqual(before, hashlib.sha256(bank.read_bytes()).hexdigest())
        nodes = [json.loads(line) for line in (folder / "nodes.jsonl").read_text().splitlines()]
        edges = [json.loads(line) for line in (folder / "edges.jsonl").read_text().splitlines()]
        return report, nodes, edges

    def test_label_aliases_share_nodes_and_keywords_are_not_synonyms(self):
        report, nodes, edges = self.run_mapping([
            record(business_scene=["delivery", "外卖/本地生活"], tech_scene=["cache", "缓存"]),
            record(question="这是未知标签测试", tech_scene=["redis"]),
        ])
        self.assertEqual(sum(n["id"] == "concept:cache" for n in nodes), 1)
        self.assertEqual(sum(e["relation"] == "TESTS" and e["dst_id"] == "concept:cache" for e in edges), 1)
        self.assertEqual(report["unknown_technical_tags"], {"redis": 1})

    def test_latin_boundaries_and_no_path_contamination(self):
        matched = mapper.Matcher(mapper.load_json(mapper.DATA / "graph_mapping_seed.json")["concepts"])
        self.assertNotIn("lua", matched.match("evaluation evaluator"))
        self.assertNotIn("rag", matched.match("storage fragment"))
        self.assertIn("lua", matched.match("Redis+Lua脚本"))
        self.assertIn("rag", matched.match("RAG检索"))
        _, _, edges = self.run_mapping([record("数据库事务是什么？", source_repo="agent_rag", source_file="agent/memory.md")])
        self.assertFalse(any(e["relation"] == "TESTS" and e["dst_id"] == "concept:agent" for e in edges))

    def test_answer_mentions_do_not_become_question_targets(self):
        _, _, edges = self.run_mapping([record("如何选择数据库？", answer="也可以考虑 Redis。")])
        self.assertTrue(any(e["relation"] == "MENTIONS" and e["dst_id"] == "concept:redis" for e in edges))
        self.assertFalse(any(e["relation"] == "TESTS" and e["dst_id"] == "concept:redis" for e in edges))

    def test_scene_has_direct_question_only_with_scoped_evidence(self):
        _, nodes, edges = self.run_mapping([
            record(source_repo="dianping_interview", source_file="dianping_interview/README.md", answer="Redis"),
            record("秒杀系统如何限流？"),
            record("如何设计其他项目？", answer="可参考黑马点评。"),
            record("黑马点评项目的挑战是什么？"),
        ])
        heima_edges = [e for e in edges if e["relation"] == "HAS_QUESTION" and e["src_id"] == "scene:project_template:heima_dianping"]
        self.assertEqual(len(heima_edges), 2)
        self.assertTrue(all(e["state"] == "draft" for e in heima_edges))
        self.assertEqual(sum(n["id"] == "concept:redis" for n in nodes), 1)
        involves = [e for e in edges if e["relation"] == "INVOLVES" and e["dst_id"] == "concept:redis"]
        self.assertTrue(involves)
        self.assertIn("occurrence_id", involves[0]["properties"]["evidence_refs"][0])

    def test_contextual_duplicates_and_code_case_are_not_collapsed(self):
        report, _, _ = self.run_mapping([
            record("为什么这样做？", source_file="one.md"),
            record("为什么这样做？", source_file="two.md"),
            record("foo 与 Foo 区别？"), record("foo 与 foo 区别？"),
        ])
        self.assertEqual(report["unique_questions"], 4)
        self.assertEqual(report["same_text_cross_document_groups"], 1)

    def test_duplicate_occurrences_keep_evidence_and_answers(self):
        report, nodes, edges = self.run_mapping([
            record(answer="原始答案 A"), record(answer="原始答案 B", company="pdd"),
        ])
        self.assertEqual(report["unique_questions"], 1)
        self.assertEqual(sum(n["node_type"] == "QuestionOccurrence" for n in nodes), 2)
        target = next(e for e in edges if e["relation"] == "TESTS" and e["dst_id"] == "concept:cache_penetration")
        self.assertEqual(len(target["properties"]["evidence_refs"]), 2)

    def test_chunks_join_documents_and_legacy_id_collisions_do_not_overwrite(self):
        rows = [record(source_url="https://example.test/source")]
        chunks = [{"id": "old-duplicate", "source_repo": "example", "source_file": "README.md", "content": rows[0]["question"]},
                  {"id": "old-duplicate", "source_repo": "example", "source_file": "other.md", "content": "另一片段"}]
        for use_zip, output in ((False, "plain"), (True, "zip")):
            with self.subTest(zip=use_zip):
                report, nodes, edges = self.run_mapping(rows, chunks=chunks, zip_input=use_zip, output=output)
                self.assertEqual(report["knowledge_records"], 2)
                self.assertEqual(report["unique_legacy_chunk_ids"], 1)
                self.assertEqual(sum(n["node_type"] == "SourceChunk" for n in nodes), 2)
                self.assertEqual(sum(n["node_type"] == "SourceDocument" for n in nodes), 2)
                self.assertEqual(sum(e["relation"] == "HAS_CHUNK" for e in edges), 2)
                support = next(e for e in edges if e["relation"] == "SUPPORTED_BY")
                self.assertTrue(support["src_id"].startswith("occurrence:"))

    def test_same_document_alone_is_not_chunk_support(self):
        _, _, edges = self.run_mapping([record()], chunks=[{
            "id": "x", "source_repo": "example", "source_file": "README.md", "content": "无关内容",
        }])
        self.assertFalse(any(e["relation"] == "SUPPORTED_BY" for e in edges))

    def test_ambiguous_companies_not_promoted(self):
        report, _, edges = self.run_mapping([record(company="coupang"), record(company="xiaozhuang")])
        self.assertEqual(report["company_values_not_promoted"], {"coupang": 1, "xiaozhuang": 1})
        self.assertFalse(any(e["relation"] == "REPORTED_AT" for e in edges))

    def test_limits_empty_questions_and_deterministic_output(self):
        rows = [record(question=""), record(question=""), record()]
        report, _, _ = self.run_mapping(rows, output="first", limit=2)
        self.assertEqual(report["question_records"], 2)
        self.assertEqual(report["unique_questions"], 2)
        self.assertEqual(report["empty_question_records"], 2)
        self.run_mapping(rows, output="second", limit=2)
        for name in ("nodes.jsonl", "edges.jsonl", "mapping_report.json", "case_studies.json", "review_sample.jsonl"):
            self.assertEqual((self.root / "first" / name).read_bytes(), (self.root / "second" / name).read_bytes())
        with self.assertRaises(FileExistsError):
            mapper.map_bank(self.root / "questions.jsonl", False, self.root / "first")

    def test_invalid_shapes_fail_loudly(self):
        with self.assertRaisesRegex(ValueError, "business_scene"):
            self.run_mapping([record(business_scene="delivery")])
        with self.assertRaisesRegex(ValueError, "positive"):
            self.run_mapping([record()], limit=0)

    def test_relation_types_and_hierarchy_cycles_are_checked(self):
        graph = mapper.Graph()
        graph.node("a", "Concept", "A")
        graph.node("b", "Concept", "B")
        graph.node("q", "Question", "Q")
        with self.assertRaises(ValueError):
            graph.edge("a", "TESTS", "q", {})
        graph.edge("a", "HAS_SUBTOPIC", "b", {})
        graph.edge("b", "HAS_SUBTOPIC", "a", {})
        with self.assertRaisesRegex(ValueError, "Cycle"):
            graph.check()


if __name__ == "__main__":
    unittest.main()

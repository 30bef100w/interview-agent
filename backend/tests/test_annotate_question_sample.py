"""Regression tests for the 5,000-question draft annotation pass."""

import importlib.util
from pathlib import Path
import unittest


BACKEND = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "annotate_question_sample", BACKEND / "scripts" / "annotate_question_sample.py"
)
annotator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(annotator)


class QuestionAnnotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.nodes, cls.parents = annotator.load_concepts(
            BACKEND / "data" / "knowledge_index_v01.json",
            BACKEND / "data" / "knowledge_index_v02_delta.json",
        )

    def labels(self, question):
        return {
            item["concept_id"]
            for item in annotator.match_concepts(question, self.nodes, self.parents)
        }

    def test_latin_word_boundaries_match_real_terms(self):
        self.assertEqual(self.labels("react 与 vue 数组中 key 的作用是什么"),
                         {"react", "vue", "ds.linear"})
        self.assertIn("rag", self.labels("什么是 RAG？"))
        self.assertIn("mcp", self.labels("MCP 和 Function Calling 有何区别？"))
        self.assertIn("mcp", self.labels("skills和mcp的区别"))
        self.assertIn("rag", self.labels("RAG是什么？"))

    def test_react_agent_and_react_frontend_are_distinguished(self):
        self.assertEqual(self.labels("什么是 ReAct？"), {"agent.react"})
        self.assertIn("react", self.labels("React 组件如何渲染？"))
        self.assertNotIn("agent.react", self.labels("React 组件如何渲染？"))

    def test_substrings_do_not_create_shell_or_linear_structure_labels(self):
        labels = self.labels("Redis 宕机时应该 fail-open 还是 fail-closed？")
        self.assertNotIn("engineering.shell_git", labels)
        labels = self.labels("请用 STAR 法介绍 Go 技术栈项目")
        self.assertNotIn("ds.linear", labels)
        labels = self.labels("消息队列为什么会积压？")
        self.assertNotIn("ds.linear", labels)
        self.assertNotIn("ds.linear", self.labels("P0 告警还是只进 badcase 队列？"))
        self.assertNotIn("ds.linear", self.labels("JVM 的堆、栈和方法区有什么区别？"))
        self.assertNotIn("ds.linear", self.labels("上下文滑动窗口截断会丢什么？"))
        self.assertIn("ds.linear", self.labels("如何用两个栈实现队列？"))

    def test_redis_replication_does_not_become_mysql_replication(self):
        labels = self.labels("请说明 Redis 主从复制的流程")
        self.assertIn("redis.ha", labels)
        self.assertNotIn("mysql.replication", labels)
        self.assertIn("mysql.replication", self.labels("MySQL 主从复制的流程是什么？"))

    def test_search_tokenizer_does_not_become_llm_tokenizer(self):
        self.assertNotIn("llm.tokenizer", self.labels("ES 分词器有哪些？"))
        self.assertIn("llm.tokenizer", self.labels("LLM 的 BPE 分词器是什么？"))

    def test_rag_pipeline_keeps_multiple_explicit_facets(self):
        labels = self.labels("RAG 全流程：文档加载、切分、向量化、检索、生成")
        self.assertTrue({"rag.preprocessing", "rag.retrieval", "embedding"} <= labels)

    def test_same_word_in_other_domain_is_not_promoted(self):
        self.assertNotIn("algorithm.graph", self.labels("链表的 Floyd 环检测怎么做？"))
        self.assertNotIn("engineering.patterns", self.labels("四种 Agent 设计模式如何选择？"))

    def test_broad_questions_can_attach_to_intermediate_concepts(self):
        self.assertEqual(self.labels("Redis 是什么？"), {"redis"})
        self.assertEqual(self.labels("Agent 的核心模块有哪些？"), {"agent"})
        self.assertEqual(self.labels("MySQL 有哪些存储引擎？"), {"mysql"})
        self.assertIn("db", self.labels("数据库应该如何选型？"))
        self.assertEqual(self.labels("进程之间有哪些通讯方式？"), {"os.process_thread"})

    def test_content_heading_is_not_forced_to_a_knowledge_point(self):
        kind = annotator.record_type(
            "37. B站最详细的Golang基础视频教程，从0到深入（保姆级教学）小白也能学会！",
            "project",
        )
        self.assertEqual(kind, "source_heading")


if __name__ == "__main__":
    unittest.main()

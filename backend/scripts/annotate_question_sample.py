#!/usr/bin/env python3
"""Annotate a reviewed question sample against the draft MG concept index.

This is an offline, model-informed and rule-assisted annotation pass.  It does
not call an API and never promotes answer-only terms to TESTS.  The output is
designed for review: uncertain or context-dependent rows remain visible rather
than being forced onto an unrelated concept.
"""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
from typing import Any
import unicodedata


RECORD_TYPES = {
    "technical_question", "system_design_question", "coding_problem",
    "project_drilldown", "behavioral_question", "source_heading",
    "tutorial_content", "requirement_spec", "malformed_or_context_missing",
}
ANNOTATION_VERSION = "0.6.0"


def norm(value: str) -> str:
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", value).strip().casefold())


def rx(*patterns: str) -> re.Pattern[str]:
    # Most rules are written as ordinary string literals so that Chinese-heavy
    # patterns stay readable.  In those literals Python turns ``\b`` into an
    # actual backspace before ``re.compile`` sees it.  Restore the intended
    # regex word boundary here; without this, rules such as React/RAG/MCP do
    # not match at all.
    def prepare(pattern: str) -> str:
        pattern = pattern.replace("\x08", r"\b")
        # Python's Unicode ``\b`` treats Chinese characters as word
        # characters.  Therefore ``\bmcp\b`` misses the very common
        # ``MCP是什么`` spelling.  For simple Latin tokens, use ASCII-only
        # boundaries so adjacent Chinese punctuation/text is accepted while
        # fragments such as ``sed`` in ``closed`` remain rejected.
        return re.sub(
            r"\\b([A-Za-z0-9_+@-]+)\\b",
            lambda match: (
                r"(?<![A-Za-z0-9_])" + match.group(1) + r"(?![A-Za-z0-9_])"
            ),
            pattern,
        )

    normalized = (prepare(pattern) for pattern in patterns)
    return re.compile("|".join(f"(?:{pattern})" for pattern in normalized), re.I)


# Ordered from narrow to broad.  A matched parent is removed when a matched
# descendant already expresses the evidence, but cross-branch labels remain.
RULES: list[tuple[str, re.Pattern[str], re.Pattern[str] | None, re.Pattern[str] | None]] = [
    ("cache.penetration", rx("缓存穿透", "cache penetration"), None, None),
    ("cache.breakdown", rx("缓存击穿", "cache breakdown"), None, None),
    ("cache.avalanche", rx("缓存雪崩", "cache avalanche"), None, None),
    ("cache.consistency", rx("缓存.{0,8}(一致性|双写)", "redis.{0,8}mysql.{0,8}一致", "延迟双删", "canal.*缓存"), None, None),
    ("cache.multilevel", rx("多级缓存", "本地缓存.{0,8}(分布式|集群|一致)", "redis.{0,8}本地缓存"), None, None),
    ("cache.rebuild", rx("逻辑过期", "缓存重建"), None, None),
    ("cache.cpu", rx("cpu.{0,5}缓存", "cache line", "缓存行"), None, None),
    ("cache.cdn", rx("cdn.{0,5}(缓存|回源)", "边缘缓存"), None, None),
    ("cache.mybatis", rx("mybatis.{0,5}缓存"), None, None),
    ("redis.data_structures", rx("redis.{0,8}(数据结构|数据类型|sds)", "string/hash/list/set/zset"), None, None),
    ("redis.sorted_set", rx("redis.{0,8}(zset|排行榜|sorted set)"), None, None),
    ("redis.persistence", rx("redis.{0,8}(rdb|aof|持久化|混合持久化)", "aof.{0,8}(fsync|持久化)"), None, None),
    ("redis.aof_rewrite", rx("aof.{0,8}(重写|文件膨胀)"), None, None),
    ("redis.ha", rx("redis.{0,8}(主从|哨兵|sentinel|cluster|高可用)", "sentinel.{0,8}(主观下线|客观下线)"), None, None),
    ("redis.expiry_eviction", rx("redis.{0,8}(过期|淘汰)", "过期删除策略", "内存淘汰"), None, None),
    ("redis.hot_key", rx("热点\s*key", "大\s*key", "hot\s*key"), None, None),
    ("redis.performance", rx("redis.{0,8}(为什么快|性能|单线程|jemalloc|读并发)"), None, None),
    ("redis.sharding", rx("redis.{0,8}(分片|哈希槽|扩容)"), None, None),
    ("redis.lua", rx("redis.{0,5}lua", "lua.{0,5}redis"), None, None),
    ("redis.stream", rx("redis.{0,5}stream", "xreadgroup"), None, None),
    ("redis", rx("\bredis\b"), None, None),
    ("distributed.lock.redis", rx("redis.{0,8}分布式锁", "redisson", "redlock"), None, None),
    ("distributed.lock.zk", rx("zookeeper.{0,8}分布式锁", "zk.{0,8}分布式锁"), None, None),
    ("distributed.consensus", rx("raft", "共识算法", "选主.{0,5}日志复制"), None, None),
    ("distributed.tcc", rx("\btcc\b", "空回滚", "事务悬挂"), None, None),
    ("distributed.transaction", rx("分布式事务", "最终一致性", "两阶段提交", "\b2pc\b", "可靠消息"), None, None),
    ("distributed.consistent_hash", rx("一致性哈希", "哈希环"), None, None),
    ("distributed.idempotency", rx("幂等", "防重", "clientoid"), None, None),
    ("distributed.unique_id", rx("分布式.{0,5}(唯一\s*id|主键\s*id)", "雪花算法"), None, None),
    ("distributed.rpc", rx("\brpc\b", "grpc", "dubbo"), None, None),
    ("distributed.ddd_boundary", rx("限界上下文", "ddd.{0,8}(边界|聚合根|实体)"), None, None),
    ("distributed.circuit_breaker", rx("熔断", "降级", "circuit breaker"), None, None),
    ("distributed.load_balancing", rx("负载均衡", "\blvs\b"), None, None),
    ("distributed.governance", rx("服务治理", "注册中心", "service mesh", "服务发现"), None, None),
    ("distributed.boundary", rx("微服务.{0,8}(拆分|边界|过度拆分|分布式单体)"), None, None),
    ("distributed", rx("分布式"), None, None),
    ("mq.rocketmq_transaction", rx("rocketmq.{0,8}事务消息"), None, None),
    ("mq.rabbitmq", rx("rabbitmq"), None, None),
    ("mq.delay", rx("延迟队列", "延时消息", "定时消息"), None, None),
    ("mq.delivery", rx("消息.{0,8}(丢失|重复消费|可靠传输|顺序性|幂等消费)", "kafka.{0,8}(不丢|顺序|可靠)"), None, None),
    ("kafka", rx("kafka"), None, None),
    ("mq", rx("消息队列", "\bmq\b", "broker.*topic.*partition"), None, None),
    ("performance.rate_limit", rx("限流", "令牌桶", "漏桶", "rpm", "tpm"), None, None),
    ("performance.seckill", rx("秒杀"), None, None),
    ("performance.inventory", rx("超卖", "扣库存", "库存一致性"), None, None),
    ("performance.diagnostics", rx("压测", "容量评估", "性能瓶颈", "qps.{0,8}(估算|提升|峰值)"), None, None),
    ("mysql.index.composite", rx("联合索引", "最左前缀"), None, None),
    ("mysql.index.lookup", rx("回表", "覆盖索引", "索引下推", "\bicp\b"), None, None),
    ("mysql.index.invalid", rx("索引失效", "隐式类型转换.{0,8}索引"), None, None),
    ("mysql.mvcc", rx("\bmvcc\b", "readview", "版本链"), None, None),
    ("mysql.gap_lock", rx("间隙锁", "next-key", "幻读"), None, None),
    ("mysql.lock", rx("mysql.{0,8}(锁|死锁)", "数据库.{0,8}(锁|行锁|表锁|意向锁|死锁)"), None, None),
    ("mysql.log", rx("undo log", "redo log", "binlog", "脏页", "checkpoint"), None, None),
    ("mysql.replication", rx("mysql.{0,8}主从", "数据库.{0,8}主从", "innodb.{0,8}主从", "seconds_behind_master"), None, None),
    ("mysql.transaction", rx("mysql.{0,8}(事务|acid|隔离级别)", "(事务|acid).{0,16}mysql", "innodb.{0,8}事务"), None, None),
    ("mysql.index", rx("mysql.{0,8}索引", "数据库.{0,8}(索引|b\+树)", "聚簇索引", "非聚簇索引"), None, rx("向量|es|elasticsearch")),
    ("db.sql", rx("sql.{0,8}(优化|慢查询|执行流程|窗口函数|join|order by)", "explain"), None, rx("text2sql|nl2sql|sql生成")),
    ("db.modeling", rx("表结构", "数据建模", "三范式", "反范式", "事实表", "维度表"), None, None),
    ("db.sharding", rx("分库分表", "水平分表", "读写分离"), None, None),
    ("mysql", rx("\bmysql\b", "\binnodb\b"), None, None),
    ("db", rx("数据库"), None, None),

    ("agent.stop_conditions", rx("agent.{0,8}(死循环|停止条件|循环检测)", "loop.{0,8}(死循环|停止)"), None, None),
    ("agent.reflection", rx("reflexion", "self-refine", "反思机制", "reflection"), None, None),
    ("agent.tree_search", rx("tree of thoughts", "\btot\b", "\blats\b", "mcts", "graph of thoughts", "\bgot\b"), None, None),
    ("agent.plan_execute", rx("plan-and-execute", "plan and execute", "planner-executor", "plan-and-solve", "rewoo"), None, None),
    ("agent.react", rx("\breact\b.{0,12}(agent|智能体|reasoning|推理|工具|范式|循环|轨迹)", "(agent|智能体).{0,12}\breact\b", "推理.{0,3}行动.{0,3}观察", "thought/action/observation"), None, rx("react\s*(js|框架|hooks|组件|源码|渲染|virtual)")),
    ("agent.planning", rx("agent.{0,8}(规划|任务拆解|动态重规划)", "llm.{0,8}规划能力", "planning.{0,8}(能力|算法)"), None, None),
    ("agent.multi", rx("multi-agent", "多\s*agent", "多智能体", "subagent", "supervisor", "handoff", "boss-worker"), None, None),
    ("agent.workflow", rx("agent.{0,5}(和|与|vs).{0,5}workflow", "workflow.{0,5}(和|与|vs).{0,5}agent", "什么时候.{0,6}workflow"), None, None),
    ("agent.tool_policy", rx("tool policy", "高风险工具", "危险操作", "工具白名单", "执行前校验"), None, None),
    ("agent.tools.side_effects", rx("工具.{0,8}(副作用|写操作|二次确认|人工审批|越权)", "误删除"), None, None),
    ("agent.tools.reliability", rx("工具调用.{0,8}(失败|错误|超时|重试|异常)", "tool.{0,8}(fail|error|retry)"), None, None),
    ("agent.tools.selection", rx("工具.{0,8}(选对|选择|路由|描述|参数纠错)", "tool description", "工具太多"), None, None),
    ("agent.tools", rx("function calling", "function call", "tool calling", "工具调用", "tool use"), None, None),
    ("mcp", rx("\bmcp\b", "model context protocol", "模型上下文协议"), None, None),
    ("skill.lifecycle", rx("skill.{0,8}(生命周期|延迟加载|归档|废弃|测试|marketplace|hub)"), None, None),
    ("skill", rx("agent skill", "skills?和mcp", "skill.{0,5}(路由|设计|编写|工具)"), None, None),
    ("agent.memory.write", rx("记忆.{0,8}(写入|更新|衰退|遗忘|中毒|去重)", "commit.{0,5}长期记忆"), None, None),
    ("agent.memory.retrieve", rx("记忆.{0,8}(检索|召回|冲突|按需|时效)", "memory.{0,8}(retrieve|recall|conflict)"), None, None),
    ("agent.memory.eval", rx("记忆系统.{0,8}(评估|benchmark)", "memory.{0,8}(评测|评估)"), None, None),
    ("agent.memory.short_term", rx("短期记忆", "short-term memory"), None, None),
    ("agent.memory.long_term", rx("长期记忆", "long-term memory"), None, None),
    ("agent.memory.episodic", rx("episodic memory", "情景记忆"), None, None),
    ("agent.memory.semantic", rx("semantic memory", "语义记忆"), None, None),
    ("agent.memory.types", rx("episodic.*semantic.*procedural", "记忆分层", "四级记忆"), None, None),
    ("agent.memory", rx("agent.{0,5}(memory|记忆)", "智能体.{0,5}记忆", "memory system"), None, None),
    ("agent.context_compression", rx("上下文.{0,8}(压缩|摘要|compaction)", "llmlingua", "prompt compression", "auto-compact"), None, None),
    ("agent.context", rx("上下文.{0,8}(窗口|管理|工程|污染|溢出|裁剪)", "context engineering", "context window"), None, None),
    ("agent.session_runtime", rx("agent.{0,8}(session|interrupt|resume|中断|恢复|后台任务)", "工作流中断.{0,5}恢复"), None, None),
    ("agent.voice_runtime", rx("语音\s*agent", "voice agent", "barge-in", "实时打断"), None, None),
    ("agent.a2a", rx("\ba2a\b", "agent-to-agent", "agentcard", "\bacp\b"), None, None),
    ("agent.harness", rx("harness engineering", "agent harness", "sandbox", "沙箱"), None, None),
    ("agent.runtime", rx("agent runtime", "constrained agent loop", "runtime.{0,5}(状态|权限|恢复)"), None, None),
    ("agent.frameworks", rx("agent.{0,8}(框架|langgraph|langchain|autogen|crewai)", "langgraph.{0,5}(和|与|vs).{0,5}langchain"), None, None),
    ("agent", rx("\bagent\b", "智能体"), None, None),

    ("rag.parsing", rx("pdf.{0,5}(解析|ocr)", "ocr.{0,8}(表格|文档|解析)", "llamaparse"), None, None),
    ("rag.permissions", rx("rag.{0,8}(权限|多租户|越权)", "检索.{0,8}无权查看"), None, None),
    ("rag.query_transform", rx("query rewrite", "query.{0,5}改写", "查询改写", "hyde", "rag-fusion"), None, None),
    ("rag.lost_middle", rx("lost in the middle", "注意力.{0,5}u\s*形", "needle in a haystack"), None, None),
    ("rag.rerank", rx("rerank", "重排序", "cross-encoder"), None, None),
    ("rag.preprocessing", rx("rag.{0,30}(分块|切块|切分|chunk|数据准备|文档切割)", "parent-child chunk", "语义切分"), None, None),
    ("embedding.eval", rx("embedding.{0,8}(评估|选型|指标|a/b)"), None, None),
    ("embedding", rx("\bembedding\b", "嵌入模型", "向量化"), None, None),
    ("vector_search.index", rx("hnsw", "ivf", "ivfflat", "faiss", "向量索引", "ann索引"), None, None),
    ("vector_search", rx("向量检索", "向量数据库", "vector database", "pgvector", "milvus", "chroma"), None, None),
    ("rag.retrieval", rx("混合检索", "hybrid search", "多路召回", "召回率", "稠密向量", "稀疏向量", "bm25", "rag.{0,30}(检索质量|检索阶段|检索结果|检索召回|进行检索|检索到|召回)", "rag.{0,40}(切分|分块).{0,20}检索", "rag.{0,30}(→|->).{0,5}检索"), None, None),
    ("rag.context", rx("rag.{0,8}(上下文|证据|引用|citation)", "检索结果.{0,8}(去重|排序|上下文)"), None, None),
    ("rag.conflict", rx("rag.{0,8}(拒答|冲突|过期|错误知识|避免胡编|幻觉)"), None, None),
    ("rag.index_update", rx("rag.{0,8}(增量|动态|持续更新)", "知识库.{0,8}(增量|动态更新)"), None, None),
    ("rag.graph", rx("graphrag", "图谱增强问答", "知识图谱.{0,8}rag"), None, None),
    ("rag.adaptive", rx("agentic rag", "adaptive rag", "agentic search", "多轮检索", "自适应检索"), None, None),
    ("rag.eval", rx("rag.{0,8}(评测|评估|准确率|指标|ragas)", "检索.{0,8}(评估|指标|正确率)"), None, None),
    ("rag.performance", rx("rag.{0,8}(延迟|性能|成本|top-?k)", "top-?k.{0,8}(选择|设置|召回)"), None, None),
    ("rag", rx("\brag\b", "检索增强生成", "知识库问答"), None, None),

    ("llm.moe", rx("\bmoe\b", "mixture of experts", "混合专家"), None, None),
    ("llm.kv_cache", rx("kv cache", "prefix cache", "prompt cache", "pagedattention", "radixattention", "continuous batching"), None, None),
    ("llm.router", rx("model router", "llm router", "模型路由", "agentic routing"), None, None),
    ("llm.gateway", rx("llm gateway", "llm.{0,3}网关", "模型网关", "大模型网关"), None, None),
    ("llm.parallel_training", rx("\bddp\b", "张量并行", "流水线并行", "3d\s*并行", "dp/ddp/tp"), None, None),
    ("llm.alignment", rx("\brlhf\b", "\bdpo\b", "\bgrpo\b", "\bppo\b", "偏好对齐", "奖励模型"), None, None),
    ("llm.finetuning", rx("微调", "fine-?tuning", "\blora\b", "\bqlora\b", "\bsft\b", "全参数微调"), None, None),
    ("llm.decoding", rx("temperature", "top-?p", "top-?k", "self-consistency", "采样参数"), None, rx("rag|召回|检索|rerank|mmr|向量")),
    ("llm.position", rx("位置编码", "rope", "m-rope", "长上下文外推"), None, None),
    ("llm.tokenizer", rx("tokenizer", "分词器", "\bbpe\b", "wordpiece", "token与字符"), None, rx("elasticsearch|\bes\b|ik分词|搜索引擎")),
    ("llm.transformer", rx("transformer", "self-attention", "自注意力", "multi-head attention", "mha", "mqa", "gqa", "flash attention", "ffn", "layernorm"), None, rx("react")),
    ("llm.prompt", rx("prompt engineering", "提示词", "system prompt", "few-shot", "zero-shot", "结构化提示"), None, rx("prompt injection|提示词注入")),
    ("llm.serving", rx("vllm", "sglang", "tensorrt-llm", "推理服务", "speculative decoding", "投机解码", "pd分离", "prefill-decode"), None, None),
    ("llm.edge_serving", rx("端侧推理", "onnx", "边云端部署"), None, None),
    ("llm", rx("大语言模型", "\bllm\b", "大模型原理"), None, None),
    ("ai.eval.judge", rx("llm-as-(a-)?judge", "模型裁判", "judge.{0,8}(偏差|可靠|校准|rubric)"), None, None),
    ("ai.eval", rx("agent.{0,8}(评测|评估|成功率|benchmark|pass@k|pass-all)", "大模型.{0,8}(评测|评估|benchmark)", "golden set"), None, None),
    ("ai.observability", rx("agent.{0,8}(可观测|trace|span|监控|告警)", "langsmith", "langfuse", "phoenix", "opentelemetry"), None, None),
    ("ai.cost_attribution", rx("token.{0,8}(成本|预算|消耗|归因|估算)", "成本核算"), None, None),
    ("ai.release", rx("ai.{0,8}(灰度|回滚|发布|失败样本回流)", "(模型|prompt|提示词).{0,16}(升级|发布).{0,16}(下降|回滚|异常)", "trace 回放"), None, None),
    ("ai.output_guard", rx("输出.{0,8}(审查|审核|撤回|安全)", "流式输出.{0,8}(违规|风险)"), None, None),

    ("multimodal.asr", rx("\basr\b", "语音转文字", "speech-to-text", "whisper", "vad", "语音活动检测"), None, None),
    ("multimodal.tts", rx("\btts\b", "语音合成", "text-to-speech"), None, None),
    ("multimodal.fusion", rx("\bclip\b", "图文.{0,5}(对齐|融合|检索)", "双塔.{0,5}跨模态"), None, None),
    ("multimodal.video", rx("视频生成", "视频大模型", "数字人", "sora", "stable video diffusion", "hunyuanvideo", "wan2", "seedance"), None, None),
    ("multimodal", rx("多模态", "vlm", "视觉语言模型", "图像.{0,3}文字"), None, None),

    ("security.prompt_injection", rx("prompt injection", "提示词注入", "间接注入", "jailbreak", "越狱"), None, None),
    ("security.tool_permissions", rx("工具.{0,8}(权限|最小权限|审计|危险操作)", "permission flow"), None, None),
    ("security.memory", rx("记忆.{0,8}(隐私|污染|注入|隔离)"), None, None),
    ("security.prompt_logging", rx("prompt.{0,8}(日志|脱敏|访问控制)"), None, None),
    ("security.sql_injection", rx("sql\s*注入"), None, None),
    ("security.ai", rx("agent.{0,8}(安全|隐私|红队|对齐|可控|可追责)", "llm.{0,8}(安全|红队)", "owasp llm"), None, None),
    ("auth.jwt", rx("\bjwt\b", "token.{0,5}(鉴权|撤销|续签)"), None, None),
    ("auth.session", rx("session.{0,8}(管理|一致性|劫持|固定|绑定)", "cookie.{0,8}(登录|安全|属性)"), None, None),
    ("auth.data", rx("字段级权限", "数据权限", "多租户.{0,8}(隔离|权限)"), None, None),
    ("auth", rx("\brbac\b", "\babac\b", "认证", "鉴权", "权限系统"), None, None),

    ("network.dns_arp", rx("\bdns\b", "\barp\b", "域名解析"), None, None),
    ("network.tcp", rx("tcp.{0,8}(三次握手|四次挥手|拥塞控制|可靠传输|time_wait|close_wait|粘包)", "三次握手", "四次挥手"), None, None),
    ("network.http", rx("http.{0,8}(缓存|强缓存|协商缓存|状态码|http/2|http/3|https|tls)", "tls.{0,8}握手", "https.{0,8}(加密|证书|握手)"), None, None),
    ("network.streaming", rx("websocket", "\bsse\b", "webrtc", "chunked", "流式传输"), None, None),
    ("netty", rx("netty", "粘包.{0,5}拆包"), None, None),
    ("os.io_multiplexing", rx("select.{0,5}poll.{0,5}epoll", "io多路复用", "epoll"), None, None),
    ("os.process_thread", rx("进程.{0,5}线程", "线程.{0,5}进程", "进程间.{0,8}(通信|通讯)", "进程之间.{0,8}(通信|通讯)", "协程.{0,5}线程"), None, None),
    ("os.deadlock", rx("死锁"), rx("线程|进程|操作系统|并发"), rx("mysql|数据库")),
    ("os.memory", rx("虚拟内存", "页表", "缺页", "内存管理", "用户态.{0,5}内核态"), None, rx("jvm|java|redis")),
    ("java.threadlocal", rx("threadlocal"), None, None),
    ("java.virtual_threads", rx("虚拟线程"), None, None),
    ("java.futures", rx("completablefuture", "\bfuture\b.{0,8}异常"), None, None),
    ("java.synchronized", rx("synchronized.{0,8}(原理|锁升级|偏向锁|轻量级锁)"), None, None),
    ("java.jmm", rx("\bjmm\b", "java内存模型", "happens-before", "volatile.{0,12}(可见|有序|i\+\+|内存屏障|作用|原理|synchronized)", "volatile.{0,8}(关键字|和|与).{0,8}synchronized"), None, None),
    ("java.locks", rx("reentrantlock", "\bcas\b", "\baqs\b", "java.{0,5}锁"), None, None),
    ("java.collections", rx("hashmap", "concurrenthashmap", "arraylist", "linkedlist", "blockingqueue", "copyonwrite"), None, None),
    ("java.concurrent", rx("java.{0,8}(并发|线程池|多线程)", "线程池.{0,8}(参数|拒绝策略|执行流程|核心线程)"), None, None),
    ("java.dynamic_proxy", rx("java.{0,5}动态代理"), None, None),
    ("java.gc_collectors", rx("\bg1\b", "\bzgc\b", "垃圾收集器"), None, None),
    ("jvm.memory", rx("\bjvm\b.{0,8}(内存|gc|oom|类加载|垃圾回收|fullgc)", "java.{0,5}(堆|gc)"), None, None),
    ("java", rx("\bjava\b"), None, None),
    ("spring.transaction", rx("@transactional", "spring.{0,8}(事务|传播)"), None, None),
    ("spring", rx("spring boot", "springboot", "spring.{0,8}(ioc|aop|bean|自动装配|启动流程)"), None, None),
    ("web.interceptors", rx("filter.{0,5}interceptor.{0,5}aop", "过滤器.{0,5}拦截器"), None, None),
    ("web.validation", rx("前后端.{0,5}校验", "字段校验"), None, None),
    ("web.framework", rx("fastapi", "restful", "接口设计", "web框架"), None, None),
    ("cpp.memory", rx("智能指针", "shared_ptr", "unique_ptr", "new.{0,5}malloc", "内存泄漏"), rx("c\+\+|cpp|指针|malloc|new"), None),
    ("cpp.stl", rx("std::vector", "\bvector\b", "unordered_map", "stl"), rx("c\+\+|cpp|容器|底层|扩容"), None),
    ("cpp.object", rx("虚函数", "虚函数表", "多态", "构造函数", "析构函数", "右值引用"), rx("c\+\+|cpp|类|继承"), None),
    ("cpp", rx("c\+\+", "\bcpp\b"), None, None),
    ("go", rx("golang", "\bgoroutine\b", "\bchannel\b", "\bgmp\b", "gin框架"), None, None),
    ("python", rx("python.{0,8}(asyncio|并发|内存|fastapi|gc)"), None, None),
    ("php", rx("\bphp\b", "laravel", "swoole", "php-fpm"), None, None),
    ("rtos", rx("rtos", "freertos", "jtag", "swd"), None, None),

    ("frontend.sse", rx("sse.{0,8}(前端|流式|实现)"), None, None),
    ("frontend.streaming_markdown", rx("流式.{0,5}markdown"), None, None),
    ("frontend.microfrontend", rx("微前端", "qiankun"), None, None),
    ("frontend.cors", rx("跨域", "同源策略", "cors"), None, None),
    ("frontend.performance", rx("前端.{0,8}(性能|首屏|白屏|分包|渲染优化)"), None, None),
    ("frontend.ai_interaction", rx("前端.{0,8}(打字机|流式|toolcall|ai模型)", "ai.{0,5}前端"), None, None),
    ("react.hooks", rx("react hooks", "usecallback", "useupdateeffect", "componentdidmount"), None, None),
    ("react.virtual_dom", rx("react.{0,5}(virtual dom|虚拟dom|渲染流程)"), None, None),
    ("react", rx("\breact\b"), None, rx("react.{0,3}(agent|范式|推理)")),
    ("vue.reactivity", rx("vue.{0,5}(响应式|更新流程)"), None, None),
    ("vue", rx("\bvue\b"), None, None),
    ("js.async", rx("promise", "async/await", "事件循环", "event loop", "宏任务", "微任务"), None, None),
    ("js", rx("javascript", "typescript", "原型链", "闭包"), None, None),

    ("data.text2sql_eval", rx("text2sql", "nl2sql", "sql生成.{0,8}(正确|校验|准确)"), None, None),
    ("data.sql_generation", rx("text2sql", "nl2sql", "自然语言转\s*sql", "生成\s*sql"), None, None),
    ("data.agent", rx("data agent", "chatbi", "问数智能体", "问数系统"), None, None),
    ("data.missing_values", rx("缺失值"), None, None),
    ("data.etl", rx("\betl\b", "数据清洗", "数据处理", "异常值"), None, None),
    ("data.warehouse", rx("数据仓库", "数仓", "事实表", "维度表", "数据血缘", "元数据"), None, None),
    ("spark.ha", rx("spark.{0,8}(高可用|ha|主备)"), None, None),
    ("spark", rx("\bspark\b"), None, None),
    ("flink.checkpoint", rx("flink.{0,8}checkpoint", "exactly-once"), None, None),
    ("flink.time", rx("flink.{0,8}(时间语义|event time|watermark|迟到事件)"), None, None),
    ("flink", rx("\bflink\b"), None, None),
    ("hive", rx("\bhive\b"), None, None),
    ("data.hadoop", rx("hadoop", "mapreduce"), None, None),
    ("data.hdfs", rx("\bhdfs\b"), None, None),

    ("engineering.docker", rx("docker", "docker-compose", "容器与虚拟机"), None, None),
    ("engineering.k8s", rx("kubernetes", "\bk8s\b", "kubectl", "kubelet", "kube-proxy"), None, None),
    ("engineering.cicd", rx("ci/cd", "jenkins", "持续集成", "灰度发布"), None, None),
    ("engineering.logs", rx("结构化日志", "全链路追踪", "trace id", "日志.{0,5}排查"), None, None),
    ("engineering.quality", rx("code review", "代码评审", "重构", "单元测试", "\btdd\b", "\bbdd\b"), None, None),
    ("engineering.patterns", rx("设计模式", "单例模式", "观察者模式", "工厂模式", "solid"), None, rx("agent.{0,8}设计模式|设计模式.{0,8}agent")),
    ("engineering.shell_git", rx("linux.{0,5}命令", "shell脚本", "\bgit\b", "\bvim\b", "\bsed\b", "\bawk\b"), None, None),
    ("engineering.delivery", rx("上线部署", "发布流程", "(上线|部署|发布|生产).{0,8}回滚", "回滚.{0,8}(上线|部署|发布|生产)", "生产环境部署"), None, None),

    ("ds.bplus", rx("b\+树", "b树.{0,3}b\+树"), None, None),
    ("ds.skiplist", rx("跳表", "skip list"), None, None),
    ("ds.hash", rx("哈希表", "hashmap", "lru"), None, None),
    ("algorithm.dp", rx("动态规划", "dp.{0,5}回溯", "背包", "最长递增子序列", "最长公共子序列"), None, None),
    ("algorithm.graph", rx("图遍历", "拓扑排序", "dijkstra", "floyd.{0,8}(最短|图|路径)", "(最短|图|路径).{0,8}floyd", "kruskal", "prim", "dfs.{0,5}bfs"), None, None),
    ("algorithm.string", rx("字符串匹配", "回文", "kmp", "ac自动机"), None, None),
    ("algorithm.search_sort", rx("排序算法", "快速排序", "归并排序", "堆排序", "二分查找", "二分搜索"), None, None),
    ("ds.tree", rx("二叉树", "红黑树", "树遍历", "最近公共祖先", "\bbst\b"), None, None),
    ("ds.linear", rx(
        "链表", "数组", "滑动窗口",
        "(什么是|实现|使用|两个|用).{0,6}栈", "栈.{0,6}(实现|特点|数据结构|出栈|入栈|先进后出)",
        "堆.{0,3}(和|与).{0,3}栈", "栈.{0,3}(和|与).{0,3}堆",
        "(什么是|实现|使用|两个栈实现).{0,8}队列", "(优先级|循环|双端)队列",
        "队列.{0,6}(特点|数据结构|底层|先进先出|fifo)", "栈.{0,8}队列", "队列.{0,8}栈",
    ), None, None),
    ("ds", rx("数据结构"), None, None),
]


PROJECT_SCENES = {
    "heima_dianping": rx("黑马点评"),
    "sky_take_out": rx("苍穹外卖", "苍穹外送"),
}


def load_concepts(base: Path, delta: Path) -> tuple[dict[str, dict[str, Any]], dict[str, set[str]]]:
    first = json.loads(base.read_text(encoding="utf-8"))
    second = json.loads(delta.read_text(encoding="utf-8"))
    nodes = {item["id"]: item for item in first["nodes"]}
    for item in second["nodes_to_add"]:
        if item["id"] in nodes:
            raise ValueError(f"Duplicate concept id: {item['id']}")
        nodes[item["id"]] = item
    parents = {key: set(value.get("parents", [])) for key, value in nodes.items()}
    return nodes, parents


def ancestors(node_id: str, parents: dict[str, set[str]]) -> set[str]:
    result, stack = set(), list(parents.get(node_id, ()))
    while stack:
        current = stack.pop()
        if current not in result:
            result.add(current)
            stack.extend(parents.get(current, ()))
    return result


def match_concepts(text: str, nodes: dict[str, dict[str, Any]], parents: dict[str, set[str]]) -> list[dict[str, str]]:
    value = norm(text)
    found: dict[str, str] = {}
    for concept_id, pattern, required, excluded in RULES:
        if concept_id not in nodes:
            continue
        if required and not required.search(value):
            continue
        if excluded and excluded.search(value):
            continue
        match = pattern.search(value)
        if match:
            found.setdefault(concept_id, match.group(0))
    # Preserve the conventional case distinction when the short term appears
    # without any other context: ReAct is the agent loop, React is the UI
    # framework.  Context-rich variants are handled by the normal rules.
    react_agent = re.search(r"(?<![A-Za-z0-9_])ReAct(?![A-Za-z0-9_])", text)
    if react_agent and "agent.react" in nodes:
        found["agent.react"] = react_agent.group(0)
        if not re.search(r"(前端|组件|hooks?|vue|jsx|dom|渲染)", value):
            found.pop("react", None)
    if "agent.react" in found and not re.search(r"(前端|组件|hooks?|vue|jsx|dom|渲染)", value):
        found.pop("react", None)
    # A message queue may be described several times in one question (for
    # example "消息队列……队列积压").  Those later occurrences must not turn
    # into the linear data-structure concept unless the wording explicitly
    # asks about a data-structure queue.
    if (
        found.get("ds.linear") == "队列"
        and "消息队列" in value
        and not re.search(r"(优先级队列|数据结构.{0,5}队列|栈.{0,5}队列|队列.{0,5}栈)", value)
    ):
        found.pop("ds.linear", None)
    if (
        found.get("ds.linear") == "滑动窗口"
        and re.search(r"(上下文|context|token|截断|对话|语音)", value)
    ):
        found.pop("ds.linear", None)
    # Keep the most specific evidence within a hierarchy.  Cross-links survive.
    remove = set()
    for child in found:
        remove.update(ancestors(child, parents) & found.keys())
    return [{"concept_id": key, "matched_text": found[key]} for key in found if key not in remove]


def record_type(question: str, category: str) -> str:
    raw, value = question.strip(), norm(question)
    if len(value) < 4 or value in {"项目", "反问", "优点", "缺点", "代码示例", "项目拷打", "项目详细", "手撕", "作业", "架构说明"}:
        return "malformed_or_context_missing"
    if re.search(r"(^|\s)(0[1-9]|1[0-9])[_、]|面经$|一面$|二面$|三面$|意向书$|待补题名|\.md\s+中|高频考点$|视频教程.*(小白|教学|入门)", raw, re.I):
        return "source_heading"
    if re.search(r"(字段名称|必填/选填|页面开发规则|触发条件、对应字段|点击【|接口设计：|表结构如下|产品原型|操作成功提示|需求分析和设计|代码开发步骤|功能测试如何进行)", raw):
        return "requirement_spec"
    if len(raw) > 450 and ("```" in raw or "实现思路" in raw or "说明：" in raw):
        return "tutorial_content"
    if re.search(r"(leetcode|剑指\s*offer|给定|给出|手写|算法题|编程题|求.*(最大|最小|概率|次数)|实现.*(函数|算法)|反转链表|二叉树.*遍历)", value):
        return "coding_problem"
    if re.search(r"(自我介绍|职业规划|为什么(想来|选择.*公司|不读研|离职)|加班|优缺点|期望薪资|offer|工作地点|兴趣爱好|绩点|保研|考研|领导|同事.*分歧|最大.*失败|最有成就感)", value):
        return "behavioral_question"
    if re.search(r"(设计一个|如何设计|系统设计|架构设计|百万\s*dau|高并发系统|企业级.*系统)", value):
        return "system_design_question"
    if category == "project" or re.search(r"(你们(项目|系统)|你的项目|项目中|实习中|介绍.*项目|项目.*(难点|亮点|负责|优化|架构|贡献)|如果重做)", value):
        return "project_drilldown"
    return "technical_question"


def intents(question: str, kind: str) -> list[str]:
    value = norm(question)
    result = []
    tests = [
        ("definition", r"(什么是|是什么|定义|概念|一句话)"),
        ("principle", r"(原理|底层|机制|如何工作|流程|过程)"),
        ("comparison", r"(区别|对比|相比| vs |优缺点|异同)"),
        ("implementation", r"(如何实现|怎么实现|代码|手写|api|使用方式)"),
        ("design", r"(如何设计|设计一个|架构|方案|系统设计)"),
        ("troubleshooting", r"(排查|定位|失败|异常|出错|怎么办|如何处理|恢复)"),
        ("optimization", r"(优化|提升|降低|加速|调优|性能)"),
        ("evaluation", r"(评估|评测|指标|准确率|成功率|怎么证明|benchmark)"),
        ("selection_tradeoff", r"(选型|如何选择|怎么选|为什么选|取舍|适用场景|什么时候用)"),
        ("security", r"(安全|权限|攻击|注入|越权|隐私|合规|风控)"),
    ]
    for name, pattern in tests:
        if re.search(pattern, value):
            result.append(name)
    if kind == "coding_problem":
        result.append("coding")
    elif kind == "behavioral_question":
        result.append("behavioral")
    elif kind == "project_drilldown":
        result.append("project_experience")
    if not result and kind in {"technical_question", "system_design_question"}:
        result.append("knowledge_recall")
    return list(dict.fromkeys(result))


def confidence(kind: str, tests: list[dict[str, str]], reasons: list[str]) -> float:
    if kind in {"source_heading", "tutorial_content", "requirement_spec"}:
        return 0.96
    if kind == "malformed_or_context_missing":
        return 0.58
    score = 0.92 if tests else 0.48
    score -= 0.04 * max(0, len(tests) - 3)
    if "context_dependent" in reasons:
        score -= 0.12
    if "ambiguous_or_broad" in reasons:
        score -= 0.08
    return round(max(0.2, min(0.98, score)), 2)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", required=True, type=Path)
    parser.add_argument("--base", required=True, type=Path)
    parser.add_argument("--delta", required=True, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--review-out", required=True, type=Path)
    parser.add_argument("--manifest-out", required=True, type=Path)
    args = parser.parse_args()
    for path in (args.out, args.review_out, args.manifest_out):
        if path.exists():
            parser.error(f"Refusing to overwrite {path}")
    nodes, parents = load_concepts(args.base, args.delta)
    rows = [json.loads(line) for line in args.sample.read_text(encoding="utf-8").splitlines() if line.strip()]
    annotations, review = [], []
    stats: Counter[str] = Counter()
    concept_counts: Counter[str] = Counter()
    for row in rows:
        question, answer = row.get("question") or "", row.get("answer") or ""
        kind = record_type(question, row.get("category") or "")
        tests = [] if kind in {"source_heading", "tutorial_content", "requirement_spec", "malformed_or_context_missing"} else match_concepts(question, nodes, parents)
        answer_hits = match_concepts(answer, nodes, parents) if answer else []
        test_ids = {item["concept_id"] for item in tests}
        mentions = [item for item in answer_hits if item["concept_id"] not in test_ids][:12]
        reasons = []
        if kind in {"source_heading", "tutorial_content", "requirement_spec", "malformed_or_context_missing"}:
            reasons.append("non_question_or_unusable_record")
        elif not tests:
            reasons.append("no_supported_concept_in_v02")
        if len(tests) > 5:
            reasons.append("many_candidate_tests")
        if re.search(r"(这个|那个|上述|为什么可以这么做|怎么进行优化|有哪些问题)$", norm(question)):
            reasons.append("context_dependent")
        if re.search(r"(缓存|memory|索引|锁)", norm(question)) and not tests:
            reasons.append("ambiguous_or_broad")
        test_ids = {item["concept_id"] for item in tests}
        if {"rag.performance", "llm.decoding"}.issubset(test_ids):
            reasons.append("ambiguous_top_k")
        if not answer:
            reasons.append("answer_empty")
        project_scenes = [key for key, pattern in PROJECT_SCENES.items() if pattern.search(norm(question))]
        annotation = {
            "annotation_version": ANNOTATION_VERSION,
            "sample_id": row["sample_id"],
            "source_index": row["source_index"],
            "source_line": row["source_line"],
            "question_sha256": hashlib.sha256(question.encode()).hexdigest(),
            "record_type": kind,
            "intent": intents(question, kind),
            "tests": tests,
            "mentions": mentions,
            "scene": {
                "technical": row.get("tech_scene") or [],
                "business": row.get("business_scene") or [],
                "project": project_scenes,
            },
            "confidence": confidence(kind, tests, reasons),
            "review_reasons": reasons,
            "provenance": {
                "method": "reviewed_ontology_rules_v1",
                "question_evidence_only_for_tests": True,
                "answer_evidence_only_for_mentions": True,
            },
        }
        annotations.append(annotation)
        stats[f"record_type:{kind}"] += 1
        stats["with_tests" if tests else "without_tests"] += 1
        stats["review_rows" if reasons else "clean_rows"] += 1
        stats["empty_answer" if not answer else "nonempty_answer"] += 1
        for item in tests:
            concept_counts[item["concept_id"]] += 1
        if reasons:
            review.append(annotation)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        for item in annotations:
            handle.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    with args.review_out.open("x", encoding="utf-8") as handle:
        for item in review:
            handle.write(json.dumps(item, ensure_ascii=False, separators=(",", ":")) + "\n")
    manifest = {
        "version": ANNOTATION_VERSION,
        "status": "draft_for_review",
        "sample": str(args.sample),
        "sample_sha256": hashlib.sha256(args.sample.read_bytes()).hexdigest(),
        "records": len(annotations),
        "concept_count": len(nodes),
        "stats": dict(sorted(stats.items())),
        "top_tests": concept_counts.most_common(30),
        "review_reason_counts": dict(sorted(Counter(
            reason for item in annotations for reason in item["review_reasons"]
        ).items())),
        "limitations": [
            "Rule-assisted first pass using the previously reviewed ontology; this run did not individually model-read every record and is not a double-annotated gold set.",
            "TESTS uses question evidence only; answer-only concepts remain MENTIONS.",
            "Rows without a supported v0.2 concept remain unlabeled and enter review instead of being forced.",
            "Original scene tags are copied as source metadata and are not treated as verified TESTS edges.",
        ],
    }
    args.manifest_out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

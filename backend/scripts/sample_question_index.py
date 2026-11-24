#!/usr/bin/env python3
"""Reproduce the coverage-oriented reading sample; no API, annotation or graph writes.

Keyword hits choose reading candidates only. They are NOT semantic labels.
Raw bank extracts belong under the git-ignored repository /data/ directory.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict, deque
import hashlib
import json
from pathlib import Path
import zipfile

MEMBER = "knowledge_base/questions_dedup.jsonl"
GROUPS = {
    "缓存": ["缓存", "redis", "击穿", "穿透", "雪崩", "一致性"],
    "数据库": ["mysql", "数据库", "索引", "事务", "分库分表", "主从", "sql"],
    "并发": ["并发", "qps", "限流", "秒杀", "超卖", "锁"],
    "分布式": ["微服务", "分布式", "rpc", "dubbo", "网关", "注册中心"],
    "消息异步": ["消息队列", "kafka", "rocketmq", "rabbitmq", "异步", "延迟队列"],
    "搜索推荐": ["搜索", "推荐", "elasticsearch", "倒排", "召回", "排序"],
    "Agent": ["agent", "智能体", "tool calling", "工具调用", "mcp", "规划"],
    "RAG": ["rag", "检索增强", "向量", "embedding", "重排序", "chunk"],
    "模型": ["大模型", "llm", "微调", "lora", "推理", "量化", "幻觉"],
    "工程安全": ["权限", "认证", "鉴权", "jwt", "越权", "监控", "日志", "docker", "k8s"],
    "前端实时": ["websocket", "netty", "前端", "react", "vue", "跨域"],
    "数据工程": ["数据清洗", "数据标注", "etl", "spark", "flink", "hive", "爬虫"],
    "项目表达": ["项目", "架构", "难点", "亮点", "优化", "为什么"],
}


def select(
    rows: list[dict], excluded: set[int] | None = None, count: int = 1000
) -> list[tuple[int, str]]:
    """Fixed protocol: 13 ordered pools x 55, then source/category round-robin."""
    if count <= 0:
        raise ValueError("count must be positive")
    selected: list[tuple[int, str]] = []
    seen: set[int] = set(excluded or ())
    for group, keywords in GROUPS.items():
        pool = []
        for i, row in enumerate(rows):
            if i in seen:
                continue
            text = " ".join([
                row.get("question") or "", row.get("answer") or "",
                " ".join(row.get("tech_scene") or []),
                " ".join(row.get("business_scene") or []),
            ]).lower()
            if any(term in text for term in keywords):
                pool.append(i)
        step = max(1, len(pool) // 55)
        for i in pool[::step][:55]:
            seen.add(i)
            selected.append((i, f"coverage_candidate:{group}"))
    buckets: dict[tuple[str, str], deque[int]] = defaultdict(deque)
    for i, row in enumerate(rows):
        buckets[(row.get("source_repo") or "", row.get("category") or "")].append(i)
    while len(selected) < count:
        progressed = False
        for key in sorted(buckets):
            bucket = buckets[key]
            while bucket and bucket[0] in seen:
                bucket.popleft()
            if bucket:
                i = bucket.popleft()
                seen.add(i)
                selected.append((i, "source_category_round_robin"))
                progressed = True
                if len(selected) == count:
                    break
        if not progressed:
            break
    return selected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bank", required=True, type=Path, help="Original knowledge_base.zip")
    parser.add_argument("--out", required=True, type=Path, help="Fresh directory under ignored /data/")
    parser.add_argument("--count", type=int, default=1000, help="Number of records to sample")
    parser.add_argument("--exclude-sample", type=Path, action="append", default=[],
                        help="Prior sample.jsonl; repeat to exclude multiple batches")
    args = parser.parse_args()
    if args.out.exists():
        parser.error("Output directory already exists; choose a fresh path.")
    with zipfile.ZipFile(args.bank) as archive:
        raw = archive.read(MEMBER)
    lines = raw.decode("utf-8-sig").splitlines()
    if any(not line.strip() for line in lines):
        raise ValueError("This fixed line-index protocol expects no blank JSONL lines")
    rows = [json.loads(line) for line in lines]
    excluded: set[int] = set()
    for sample_path in args.exclude_sample:
        with sample_path.open(encoding="utf-8") as handle:
            for line_no, line in enumerate(handle, 1):
                if not line.strip():
                    continue
                value = json.loads(line)
                index = value.get("source_index")
                if not isinstance(index, int) or not (0 <= index < len(rows)):
                    raise ValueError(f"Invalid source_index at exclude sample line {line_no}")
                excluded.add(index)
    picks = select(rows, excluded, args.count)
    if len(picks) != args.count:
        raise ValueError(f"Bank cannot supply {args.count} records under this protocol")
    records = [{"sample_id": f"S{n:04}", "source_index": i, "source_line": i + 1,
                "selection_reason": reason, **rows[i]}
               for n, (i, reason) in enumerate(picks, 1)]
    summary = {
        "protocol": ("knowledge_index_coverage_v2_exclusion_aware" if excluded
                     else "knowledge_index_coverage_v1"),
        "member": MEMBER,
        "member_sha256": hashlib.sha256(raw).hexdigest(),
        "bank_records": len(rows), "excluded_prior_records": len(excluded),
        "sample_records": len(records),
        "distinct_exact_question_texts": len({r["question"] for r in records}),
        "empty_answers": sum(not r.get("answer") for r in records),
        "source_repositories": dict(Counter(r.get("source_repo") for r in records)),
        "categories": dict(Counter(r.get("category") for r in records)),
        "selection_reasons": dict(Counter(r["selection_reason"] for r in records)),
        "limitations": [
            "Coverage-oriented, ordered lexical pools, not an unbiased random sample.",
            "Selection reasons are not TESTS labels or precision/recall measurements.",
            "Raw entries include headings, duplicate texts and context-dependent questions.",
            "Source bank and extracted answers are not independently verified technical truth.",
        ],
    }
    args.out.mkdir(parents=True)
    with (args.out / "sample.jsonl").open("x", encoding="utf-8") as handle:
        for row in records:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    with (args.out / "manifest.json").open("x", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

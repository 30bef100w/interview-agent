"""每日一题：全站同一道，按日期轮换企业，模型审核后缓存。"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from datetime import date
from functools import lru_cache
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.daily import DailyQuestion
from app.services.job_roles import load_companies
from app.services.llm.client import OpenAiLlm
from app.services.llm.manager import resolve_llm_config

logger = logging.getLogger(__name__)

BANK = (
    Path(__file__).resolve().parents[3]
    / "data"
    / "graph"
    / "2026-11-12-complete-45033"
    / "source_records.jsonl"
)
CANDIDATES_PER_COMPANY = 40
MAX_REVIEWS = 3

CODING_RE = re.compile(
    r"手写|手撕|手敲|编写.{0,8}代码|写.{0,8}代码|实现.{0,10}代码|代码实现|编程实现|编码实现|补全.{0,8}代码|给出.{0,8}代码"
)


@lru_cache(maxsize=1)
def _load_bank() -> list[dict]:
    items: list[dict] = []
    if not BANK.exists():
        logger.warning("daily question bank not found: %s", BANK)
        return items
    for line in BANK.open(encoding="utf-8"):
        if not line.strip():
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        if rec.get("record_status") != "labeled":
            continue
        raw = rec.get("raw_record") or {}
        if raw.get("category") != "bagu":
            continue
        company = str(raw.get("company") or "").strip()
        text = str(raw.get("question") or "").strip()
        if not company or not text:
            continue
        if len(text) < 8 or len(text) > 220:
            continue
        if CODING_RE.search(text):
            continue
        items.append(
            {
                "question_id": str(rec.get("question_id") or ""),
                "text": text,
                "answer": str(raw.get("answer") or "").strip(),
                "company": company,
                "roles": [str(r) for r in (raw.get("roles") or [])],
            }
        )
    return items


def _company_name(company_id: str) -> str:
    for company in load_companies().get("companies", []):
        if company.get("id") == company_id:
            return str(company.get("name") or company_id)
    return company_id


def _build_llm() -> OpenAiLlm:
    cfg = resolve_llm_config("deepseek", "deepseek-chat", "", use_default=True)
    return OpenAiLlm(
        provider=cfg["provider"],
        model=cfg["model"],
        base_url=cfg["base_url"],
        api_key=cfg["api_key"],
        input_price_per_m=cfg["input_price_per_m"],
        output_price_per_m=cfg["output_price_per_m"],
    )


def _review_with_model(llm: OpenAiLlm, item: dict) -> tuple[bool, dict]:
    system = (
        "你是面试题库审核员。判断一道题能否作为产品首页的「每日一题」发布。"
        "要求：题干完整、可独立作答、不是纯记忆填空或主观闲聊、企业标签与题目内容不冲突、"
        "难度适合大多数后端/技术岗位。必须是能口头回答的概念/原理/场景题；"
        "凡是要求手写代码、写代码、实现代码、算法编程、补全代码的题目，一律 ok=false。只返回 JSON："
        '{"ok": true/false, "reason": "一句话理由", "difficulty": 1-5}'
    )
    user = json.dumps(
        {
            "company": _company_name(item["company"]),
            "roles": item["roles"],
            "question": item["text"],
        },
        ensure_ascii=False,
    )
    data = llm.chat_json(system, user)
    return bool(data.get("ok")), {
        "reason": str(data.get("reason") or "").strip()[:200],
        "difficulty": int(data.get("difficulty") or 3),
    }


def _to_payload(row: DailyQuestion) -> dict:
    try:
        review = json.loads(row.review or "{}")
    except json.JSONDecodeError:
        review = {}
    return {
        "day": row.day,
        "available": True,
        "question": {
            "text": row.text,
            "company": {"id": row.company_id, "name": row.company_name},
            "roles": [r for r in (row.roles or "").split(",") if r],
            "difficulty": row.difficulty,
        },
        "review": review,
    }


def get_daily_question(db: Session) -> dict:
    day = date.today().isoformat()
    cached = db.scalars(select(DailyQuestion).where(DailyQuestion.day == day)).first()
    if cached is not None:
        return _to_payload(cached)

    bank = _load_bank()
    if not bank:
        return {"day": day, "available": False, "reason": "题库暂未加载"}

    companies = [str(c.get("id")) for c in load_companies().get("companies", []) if c.get("id")]
    if not companies:
        return {"day": day, "available": False, "reason": "企业清单为空"}

    llm: OpenAiLlm | None
    try:
        llm = _build_llm()
    except Exception:  # noqa: BLE001
        logger.exception("daily question llm init failed")
        llm = None

    ordinal = date.fromisoformat(day).toordinal()
    for offset in range(min(len(companies), 6)):
        company = companies[(ordinal + offset) % len(companies)]
        pool = [item for item in bank if item["company"] == company]
        if not pool:
            continue
        pool.sort(key=lambda item: hashlib.sha1(item["text"].encode("utf-8")).hexdigest())
        start = (ordinal * 7) % len(pool)
        candidates = [
            pool[(start + index) % len(pool)]
            for index in range(min(len(pool), CANDIDATES_PER_COMPANY))
        ]
        reviewed = 0
        for item in candidates:
            if reviewed >= MAX_REVIEWS:
                break
            reviewed += 1
            ok = True
            review: dict = {}
            if llm is not None:
                try:
                    ok, review = _review_with_model(llm, item)
                except Exception:  # noqa: BLE001
                    logger.exception("daily question review failed")
                    ok = True
                    review = {"degraded": True, "reason": "模型审核暂时不可用"}
            if not ok:
                continue
            row = DailyQuestion(
                day=day,
                question_id=item["question_id"],
                text=item["text"],
                answer=item["answer"],
                company_id=company,
                company_name=_company_name(company),
                roles=",".join(item["roles"]),
                difficulty=int(review.get("difficulty") or 3),
                review=json.dumps(review, ensure_ascii=False),
            )
            db.add(row)
            db.commit()
            db.refresh(row)
            return _to_payload(row)

    return {"day": day, "available": False, "reason": "今天暂时没有可用的题目"}
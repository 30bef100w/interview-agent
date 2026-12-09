"""面试会话 API：创建会话（开场）→ 提交回答推进状态机 → 写 Question/Answer/ScoreReport 行。

answer 接口有两个版本：普通 JSON（兼容旧客户端/脚本）与 SSE 流式（前端打字机）。
"""
import json
import re
import queue
import threading
from datetime import datetime, timezone

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from fastapi.responses import Response, StreamingResponse
import logging
import time

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.services.create_timing_log import begin as trace_begin, finish as trace_finish
from app.services.client_errors import public_error_message
from app.services.interview_stream import QuestionTextPacer, question_display_events, split_visible_text

logger = logging.getLogger(__name__)

from app.api.deps import get_current_user
from app.db import SessionLocal, get_db
from app.models import (
    Answer,
    InterviewSession,
    LLMUsage,
    Question,
    Resume,
    ScoreReport,
    User,
    UserLlmSetting,
)
from app.schemas.api import (
    AnswerOut,
    AnswerRequest,
    CreateProgressOut,
    CreateSessionRequest,
    SessionOut,
)
from app.schemas.interview import InterviewState
from app.services.billing import (
    assert_platform_allowed,
    reserve_session_quota,
    touch_active,
    uses_platform_key,
)
from app.services.interviewer_engine import InterviewEngine
from app.services.llm.client import OpenAiLlm, StreamingLlm, UsageSink
from app.services.llm.manager import resolve_llm_config
from app.services.interview_operations import run_operation
from app.services.creation_recovery import CREATION_TIMEOUT_SECONDS, fail_creation

router = APIRouter(prefix="/api/interview", tags=["interview"])


def _engine_for(
    db: Session,
    user: User,
    session_id: int | None = None,
    *,
    enforce_quota: bool = True,
) -> InterviewEngine:
    """按用户 LLM 配置构造引擎（带用量统计）；未配置的用户走系统默认 key。"""
    platform = uses_platform_key(db, user.id)
    if enforce_quota and platform:
        funded_session = db.get(InterviewSession, session_id) if session_id else None
        if funded_session is not None and funded_session.user_id != user.id:
            raise HTTPException(404, "面试会话不存在")
        if funded_session is not None and funded_session.billing_source == "user":
            raise HTTPException(409, "本场使用自填 Key 创建，请恢复自填 Key 后继续，或重新创建平台面试")
        funded = funded_session is not None and (
            funded_session.quota_state in {"reserved", "consumed"}
            or (funded_session.billing_source == "legacy" and funded_session.status in {"active", "finished"})
        )
        if not funded:
            assert_platform_allowed(db, user)
    setting = db.scalars(
        select(UserLlmSetting).where(UserLlmSetting.user_id == user.id)
    ).first()
    if setting is None:
        cfg = resolve_llm_config("deepseek", "deepseek-chat", "", use_default=True)
    else:
        cfg = resolve_llm_config(
            setting.provider, setting.model, setting.api_key_encrypted, bool(setting.is_default),
            getattr(setting, "custom_base_url", ""), getattr(setting, "custom_model", ""),
        )
    sink = UsageSink(user.id, session_id, db, used_platform_key=platform)
    llm = OpenAiLlm(
        provider=cfg["provider"],
        model=cfg["model"],
        base_url=cfg["base_url"],
        api_key=cfg["api_key"],
        input_price_per_m=cfg["input_price_per_m"],
        output_price_per_m=cfg["output_price_per_m"],
        on_usage=sink.record,
        used_platform_key=platform,
    )
    return InterviewEngine(llm)


def _get_owned_session(db: Session, session_id: int, user_id: int) -> InterviewSession:
    session = db.get(InterviewSession, session_id)
    if session is None or session.user_id != user_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="面试会话不存在")
    return session


def _load_state(session: InterviewSession) -> InterviewState:
    if not session.state_json:
        if session.status == "failed":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="本场规划失败，还没有生成题单。请再开一场。",
            )
        if session.status == "creating":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="题单还在规划，请稍后再进。",
            )
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="本场没有可用进度，请再开一场。",
        )
    return InterviewState.from_dict(json.loads(session.state_json))


def _save_state(session: InterviewSession, state: InterviewState) -> None:
    session.state_json = json.dumps(state.to_dict(), ensure_ascii=False)
    session.stages = state.stage
    session.current_q_index = state.cursor
    session.rounds_used = state.rounds_used
    session.plan_json = json.dumps(state.plan, ensure_ascii=False)


def _build_session_view(session: InterviewSession, state: InterviewState) -> dict:
    """会话前台视图（HTTP GET / WS snapshot 共用）。"""
    current_coding = None
    if state.stage == "ASKING" and state.cursor < len(state.plan):
        q = state.plan[state.cursor]
        if q["type"] == "coding":
            from app.services.question_bank import build_problem_view

            current_coding = build_problem_view(q.get("slug", ""))
    return {
        "session_id": session.id,
        "version": session.version,
        "processing": bool(session.pending_operation),
        "last_submission_id": session.last_submission_id,
        "mode": session.interview_mode,
        "type": session.interview_type,
        "resume_id": session.resume_id,
        "target_role": session.target_role or "",
        "target_company": session.target_company or "",
        "status": session.status,
        "stage": state.stage,
        "history": state.history,
        "topics": [q["topic"] for q in state.plan],
        "current_coding": current_coding,
        "rounds_used": state.rounds_used,
        "total_rounds": state.total_rounds,
    }


def _collect_avoid_topics(db: Session, user_id: int, scope: str) -> list[str]:
    """按去重范围收集历史题主题/题干摘要，供规划官避开 + 规划后相似检查。"""
    if scope == "none":
        return []
    # all = 永久去重：尽量拉全量历史场次
    limit = {"last5": 5, "last10": 10, "all": 300}.get(scope, 0)
    if limit <= 0:
        return []
    rows = db.scalars(
        select(InterviewSession)
        .where(
            InterviewSession.user_id == user_id,
            InterviewSession.plan_json.is_not(None),
        )
        .order_by(InterviewSession.id.desc())
        .limit(limit)
    ).all()
    topics: list[str] = []
    seen: set[str] = set()

    def _add(raw: str) -> None:
        text = str(raw or "").strip()
        if not text:
            return
        key = text[:80]
        if key in seen:
            return
        seen.add(key)
        topics.append(text[:200])

    for s in rows:
        try:
            plan = json.loads(s.plan_json or "[]")
        except json.JSONDecodeError:
            plan = []
        for q in plan:
            if not isinstance(q, dict):
                continue
            _add(str(q.get("topic") or ""))
            _add(str(q.get("text") or ""))
            _add(str(q.get("bank_question") or ""))
            if q.get("type") == "coding" and q.get("slug"):
                _add(f"coding:{q['slug']}")
        # 库内 Question 原文（实际问出口语，规划后检查主要靠这个）
        qrows = db.scalars(
            select(Question).where(Question.session_id == s.id).limit(40)
        ).all()
        for qr in qrows:
            _add(qr.text or "")
        if len(topics) >= 400:
            break
    return topics[:400]


def _collect_asked_norms(db: Session, user_id: int, scope: str, target_role: str) -> set[str]:
    """召回去重：历史面试问过的完整题目（归一化），检索时重罚/几乎排除。

    来源：ScoreReport.per_question + Question 表 + plan 里 bank_question。
    """
    if scope == "none":
        return set()
    limit = {"last5": 5, "last10": 10, "all": 300}.get(scope, 0)
    if limit <= 0:
        return set()
    rows = db.scalars(
        select(InterviewSession)
        .where(InterviewSession.user_id == user_id)
        .order_by(InterviewSession.id.desc())
        .limit(limit * 2)
    ).all()
    if target_role:
        same = [r for r in rows if (r.target_role or "") == target_role][:limit]
        if len(same) < max(1, limit // 2):
            same += [r for r in rows if r not in same][: limit - len(same)]
        rows = same
    else:
        rows = rows[:limit]

    norms: set[str] = set()

    def _add_norm(text: str) -> None:
        t = re.sub(r"\W+", "", (text or "").lower())
        if len(t) >= 8:
            norms.add(t)

    for s in rows:
        rep = db.scalars(
            select(ScoreReport).where(ScoreReport.session_id == s.id)
        ).first()
        if rep:
            try:
                report = json.loads(rep.report_json)
            except json.JSONDecodeError:
                report = {}
            for q in report.get("per_question") or []:
                _add_norm(str(q.get("question") or ""))
        qrows = db.scalars(
            select(Question).where(Question.session_id == s.id).limit(40)
        ).all()
        for qr in qrows:
            _add_norm(qr.text or "")
        try:
            plan = json.loads(s.plan_json or "[]")
        except json.JSONDecodeError:
            plan = []
        for q in plan:
            if not isinstance(q, dict):
                continue
            _add_norm(str(q.get("bank_question") or ""))
            _add_norm(str(q.get("text") or ""))
            _add_norm(str(q.get("topic") or ""))
    return norms


def _review_focus_hint(db: Session, user_id: int) -> str:
    """复习模式：从成长档案取最高优建议的 practice_focus。"""
    from app.services.growth import build_growth_timeline

    sessions = db.scalars(
        select(InterviewSession)
        .where(
            InterviewSession.user_id == user_id,
            InterviewSession.status == "finished",
        )
        .order_by(InterviewSession.started_at.asc())
        .limit(50)
    ).all()
    if not sessions:
        return ""
    reports = {
        r.session_id: r
        for r in db.scalars(
            select(ScoreReport).where(ScoreReport.session_id.in_([s.id for s in sessions]))
        ).all()
    }
    rows = []
    for s in sessions:
        rep = reports.get(s.id)
        if not rep:
            continue
        try:
            report = json.loads(rep.report_json)
        except json.JSONDecodeError:
            continue
        rows.append(
            {
                "session_id": s.id,
                "started_at": s.started_at.isoformat() if s.started_at else "",
                "mode": s.interview_mode,
                "type": s.interview_type,
                "target_role": s.target_role or "",
                "report": report,
            }
        )
    if not rows:
        return ""
    data = build_growth_timeline(rows)
    suggestions = data.get("practice_suggestions") or []
    for s in suggestions:
        focus = (s.get("practice_focus") or "").strip()
        if focus and s.get("kind") != "default":
            return focus[:500]
    gaps = data.get("recurring_gaps") or []
    if gaps:
        texts = []
        for g in gaps[:5]:
            if isinstance(g, dict):
                texts.append(str(g.get("text") or "")[:40])
            else:
                texts.append(str(g)[:40])
        texts = [t for t in texts if t]
        if texts:
            return "本场请优先复盘以下反复短板：" + "；".join(texts)
    return ""


def _parse_stored_report(raw: str | None) -> dict:
    try:
        data = json.loads(raw or "")
        parsed_ok = True
    except json.JSONDecodeError:
        data = {}
        parsed_ok = False
    if not isinstance(data, dict):
        data = {"summary": str(data)}
    out = {
        "summary": "",
        "overall_score": None,
        "dimension_scores": {},
        "per_question": [],
        "strengths": [],
        "weaknesses": [],
        "suggestions": [],
        **data,
    }
    if not isinstance(out.get("dimension_scores"), dict):
        out["dimension_scores"] = {}
    for key in ("per_question", "strengths", "weaknesses", "suggestions"):
        if not isinstance(out.get(key), list):
            out[key] = []
    if not parsed_ok and not str(out.get("summary") or "").strip():
        out["summary"] = "报告数据无法解析，面试过程仍保留在本场记录里。"
    return out


def _validated_report(
    session: InterviewSession, report: dict, db: Session | None = None
) -> dict:
    """对外展示前再跑引擎硬校验，保证逐题分是校验后的最终分。"""
    if not isinstance(report, dict):
        return {}
    report = dict(report)
    report.pop("per_question_calibrated", None)
    if not session.state_json or db is None:
        return report
    try:
        state = InterviewState.from_dict(json.loads(session.state_json))
        user = db.get(User, session.user_id)
        if user is None:
            return report
        engine = _engine_for(db, user, session.id, enforce_quota=False)
        return engine._sanitize_report(state, report)
    except Exception:
        return report


def _question_row(db: Session, session_id: int, q_index: int, q: dict) -> Question:
    row = Question(
        session_id=session_id,
        q_index=q_index,
        question_type="qa",
        text=q["text"],
        rubric_json=q.get("rubric") or None,
    )
    db.add(row)
    db.flush()
    return row


def _answer_row(
    db: Session, session_id: int, question_id: int, text: str, pq: dict
) -> None:
    score = pq.get("score")
    db.add(
        Answer(
            session_id=session_id,
            question_id=question_id,
            content=text,
            score_json=json.dumps(
                {k: pq.get(k) for k in ("score", "strengths", "weaknesses")},
                ensure_ascii=False,
            )
            if score is not None
            else None,
        )
    )


@router.get("/session/{session_id}")
def get_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_owned_session(db, session_id, current_user.id)
    state = _load_state(session)
    return _build_session_view(session, state)


@router.post("/session/{session_id}/abandon")
def abandon_session(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """中途退出：结束本场但不生成报告。可从历史里看到「已退出」。"""
    return run_operation(db, session_id, current_user.id, "abandon", {},
                         lambda session: _abandon(session))


def _abandon(session: InterviewSession) -> dict:
    state = _load_state(session)
    state.stage = "FINISHED"
    state.history.append(
        {
            "role": "interviewer",
            "text": "候选人选择中途退出本场面试。本场不生成完整报告，可随时再开一场独立模拟。",
        }
    )
    _save_state(session, state)
    session.status = "abandoned"
    session.finished_at = datetime.now(timezone.utc)
    return {
        "session_id": session.id,
        "status": session.status,
        "stage": state.stage,
        "message": "已退出本场面试",
    }


@router.get("/session/{session_id}/report")
def get_report(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    session = _get_owned_session(db, session_id, current_user.id)
    report_row = db.scalars(
        select(ScoreReport).where(ScoreReport.session_id == session_id)
    ).first()
    if report_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="报告尚未生成"
        )
    report = _validated_report(session, _parse_stored_report(report_row.report_json), db)
    return {
        "session_id": session.id,
        "mode": session.interview_mode,
        "type": session.interview_type,
        "created_at": report_row.created_at,
        "report": report,
    }


@router.get("/session/{session_id}/report/export")
def export_report(
    session_id: int,
    format: str = "docx",
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """面试报告导出为 Word（.docx）或 PDF。"""
    from app.services.report_export import build_report_docx
    from app.services.report_pdf import build_report_pdf

    session = _get_owned_session(db, session_id, current_user.id)
    report_row = db.scalars(
        select(ScoreReport).where(ScoreReport.session_id == session_id)
    ).first()
    if report_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="报告尚未生成"
        )
    report = _validated_report(session, _parse_stored_report(report_row.report_json), db)
    mode_label = (
        "全流程混合面"
        if session.interview_mode == "full"
        else f"专项专场 · {session.interview_type}"
    )
    meta = {
        "mode_label": mode_label,
        "created_at": report_row.created_at.strftime("%Y-%m-%d %H:%M"),
    }
    fmt = (format or "docx").lower()
    if fmt == "pdf":
        buf = build_report_pdf(report, meta)
        return Response(
            content=buf,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="interview_report_{session_id}.pdf"'
            },
        )
    buf = build_report_docx(report, meta)
    return Response(
        content=buf,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={
            "Content-Disposition": f'attachment; filename="interview_report_{session_id}.docx"'
        },
    )


_CREATE_STEP_META: dict[str, tuple[int, str]] = {
    "begin": (5, "准备规划"),
    "opening_llm": (12, "生成开场白"),
    "retrieval_role_filter": (22, "岗位真题过滤"),
    "graph_seed_resolution": (26, "解析项目场景与知识点"),
    "graph_project_retrieve": (30, "MG/KG 双路召回"),
    "graph_project_rerank": (38, "项目参考题语义排序"),
    "graph_project_done": (44, "项目检索完成"),
    "graph_retrieval": (45, "图检索完成"),
    "b_lane_query": (26, "勾选本场技术点"),
    "retrieval_scene_filter": (32, "场景真题过滤"),
    "project_chains": (48, "生成项目拷打链"),
    "plan_retrieval": (55, "检索题库与项目素材"),
    "router": (62, "分配面试节奏"),
    "planner_llm": (75, "规划官出题"),
    "bagu_inject": (88, "注入八股题库"),
    "build_plan": (92, "规划官拼题单"),
    "engine_done": (98, "校验题单"),
    "finish": (100, "规划完成"),
    "failed": (0, "规划失败"),
}


def _create_trace_path(session_id: int):
    from pathlib import Path

    return Path(__file__).resolve().parents[2] / "logs" / "create_trace" / f"{session_id}.json"


def _read_create_trace(session_id: int) -> dict | None:
    path = _create_trace_path(session_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None


def _friendly_create_error(raw: str) -> str:
    text = (raw or "").strip()
    low = text.lower()
    if not text:
        return "规划阶段异常，请稍后重试"
    if "authentication" in low or "invalid api key" in low or "401" in low:
        return "模型 API Key 无效或已过期，请到「模型设置」改回系统默认或更换 Key"
    if "insufficient" in low or "余额" in text or "quota" in low:
        return "模型账户余额或额度不足，请检查 Key 对应平台余额"
    if "timeout" in low or "timed out" in low:
        return "模型接口超时，请稍后重试"
    if "rate limit" in low or "429" in low:
        return "模型接口限流，请稍后再试"
    return text[:240]


def _read_create_failure_detail(session_id: int) -> str:
    data = _read_create_trace(session_id)
    if not data:
        return ""
    for step in reversed(data.get("steps") or []):
        if str(step.get("step") or "") == "failed":
            return _friendly_create_error(str(step.get("error") or ""))
    return ""


def _read_create_progress(session_id: int) -> tuple[int, str, str]:
    data = _read_create_trace(session_id)
    if not data:
        return 3, "准备规划", "begin"
    steps = data.get("steps") or []
    if not steps:
        return 3, "准备规划", "begin"
  # 取已记录步骤里进度最高的一步，避免长耗时子步骤未落盘时 UI 回退
    best_step = "begin"
    best_progress = 0
    best_label = "准备规划"
    for row in steps:
        step = str(row.get("step") or "begin")
        progress, label = _CREATE_STEP_META.get(step, (12, "规划中"))
        explicit = row.get("progress")
        if isinstance(explicit, int) and not isinstance(explicit, bool) and 0 <= explicit <= 99:
            progress = explicit
        if progress >= best_progress:
            best_progress = progress
            best_step = step
            best_label = str(row.get("label") or label)
    return best_progress, best_label, best_step


def _plan_session_background(session_id: int, user_id: int, payload: dict, meta: dict) -> None:
    from app.services.create_timing_log import step as trace_step

    db = SessionLocal()
    api_t0 = time.perf_counter()
    try:
        session = db.get(InterviewSession, session_id)
        user = db.get(User, user_id)
        resume = db.get(Resume, meta["resume_id"])
        if session is None or user is None or resume is None:
            fail_creation(db, session_id)
            return
        if session.status != "creating":
            return
        if int(user.is_disabled or 0):
            raise HTTPException(403, "账号已被禁用")
        profile = json.loads(resume.profile_json) if resume.profile_json else {}
        state, _opening = _engine_for(db, user, session.id).create(
            session.id,
            resume.raw_text,
            profile,
            payload["question_count"],
            payload["interview_mode"],
            payload["interview_type"],
            target_role=payload.get("target_role") or "",
            target_company=payload.get("target_company") or "",
            job_description=payload.get("job_description") or "",
            practice_focus=meta.get("practice_focus") or "",
            skip_coding=bool(meta.get("skip_coding")),
            review_mode=bool(payload.get("review_mode")),
            avoid_topics=list(meta.get("avoid_topics") or []),
            asked_norms=set(meta.get("asked_norms") or []),
        )
        _save_state(session, state)
        session.status = "active"
        if session.quota_state == "reserved":
            session.quota_state = "consumed"
        touch_active(user)
        db.commit()
        logger.info(
            "create_session_done session=%s elapsed_s=%.2f plan_len=%d chains=%d",
            session.id,
            time.perf_counter() - api_t0,
            len(state.plan or []),
            len(state.project_chains or []),
        )
        trace_finish(
            session.id,
            api_elapsed_s=round(time.perf_counter() - api_t0, 2),
            plan_len=len(state.plan or []),
            chains=len(state.project_chains or []),
            timings=getattr(state, "create_timings", None) or {},
        )
    except Exception as exc:
        db.rollback()
        fail_creation(db, session_id)
        try:
            trace_step(session_id, "failed", error=str(exc)[:400])
        except Exception:  # noqa: BLE001
            logger.exception("create_trace failed session=%s", session_id)
        try:
            from app.services.session_guard_log import log_guard

            log_guard(session_id, "create_failed", error=str(exc)[:200])
        except Exception:  # noqa: BLE001
            logger.exception("session_guard log failed session=%s", session_id)
        try:
            from app.services.feishu_notify import send_ops_alert

            send_ops_alert(
                "面试规划失败",
                session_id=session_id,
                user_id=user_id,
                role=(payload.get("target_role") or "")[:80],
                error=str(exc)[:400],
            )
        except Exception:  # noqa: BLE001
            pass
        logger.exception("create_session_failed session=%s", session_id)
    finally:
        db.close()


@router.post("/session", response_model=SessionOut, status_code=status.HTTP_201_CREATED)
def create_session(
    payload: CreateSessionRequest,
    background_tasks: BackgroundTasks,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SessionOut:
    # 平台 Key 额度门禁：用尽则禁止创建（自填 Key 不扣次）
    assert_platform_allowed(db, current_user)
    platform = uses_platform_key(db, current_user.id)

    resume = db.get(Resume, payload.resume_id)
    if resume is None or resume.user_id != current_user.id or resume.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="简历不存在")

    practice_focus = (payload.practice_focus or "").strip()
    if payload.review_mode:
        review_hint = _review_focus_hint(db, current_user.id)
        if review_hint:
            practice_focus = (
                f"{practice_focus}\n{review_hint}".strip()
                if practice_focus
                else review_hint
            )[:500]

    avoid_topics = _collect_avoid_topics(db, current_user.id, payload.dedup_scope)
    asked_norms = _collect_asked_norms(
        db, current_user.id, payload.dedup_scope, (payload.target_role or "").strip()
    )
    skip_coding = bool(payload.skip_coding) and payload.interview_mode == "full"

    logger.info(
        "create_session_start user=%s resume_id=%s mode=%s rounds=%s role=%s",
        current_user.id,
        payload.resume_id,
        payload.interview_mode,
        payload.question_count,
        (payload.target_role or "").strip() or "(none)",
    )

    # 先落库拿到 session.id 并立刻 commit，释放 SQLite 写锁；
    # 否则引擎里 LLM/题库检索会把事务拖很久，并发请求直接 database is locked。
    session = InterviewSession(
        user_id=current_user.id,
        resume_id=resume.id,
        interview_mode=payload.interview_mode,
        interview_type=payload.interview_type,
        question_count=payload.question_count,
        status="creating",
        target_role=(payload.target_role or "").strip(),
        target_company=(payload.target_company or "").strip(),
        creation_deadline=time.time() + CREATION_TIMEOUT_SECONDS,
    )
    reserve_session_quota(db, current_user, session)
    db.add(session)
    db.commit()
    db.refresh(session)
    trace_begin(
        session.id,
        user_id=current_user.id,
        resume_id=payload.resume_id,
        mode=payload.interview_mode,
        rounds=payload.question_count,
        role=(payload.target_role or "").strip(),
        company=(payload.target_company or "").strip(),
    )

    background_tasks.add_task(
        _plan_session_background,
        session.id,
        current_user.id,
        payload.model_dump(),
        {
            "resume_id": resume.id,
            "practice_focus": practice_focus,
            "avoid_topics": avoid_topics,
            "asked_norms": sorted(asked_norms),
            "skip_coding": skip_coding,
            "platform": platform,
        },
    )

    return SessionOut(
        session_id=session.id,
        status="creating",
        stage="",
        message="",
        settings_applied={
            "skip_coding": skip_coding,
            "dedup_scope": payload.dedup_scope,
            "avoid_topic_count": len(avoid_topics),
            "review_mode": bool(payload.review_mode),
            "question_count": payload.question_count,
            "used_platform_key": platform,
            "platform_quota_remaining": int(current_user.platform_quota or 0),
        },
    )


@router.get("/session/{session_id}/create-progress", response_model=CreateProgressOut)
def get_create_progress(
    session_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CreateProgressOut:
    session = _get_owned_session(db, session_id, current_user.id)
    if session.status == "creating" and session.creation_deadline and session.creation_deadline <= time.time():
        fail_creation(db, session_id, expired_only=True)
        db.refresh(session)
    if session.status == "active":
        state = _load_state(session)
        plan_types = [str(q.get("type") or "") for q in (state.plan or [])]
        return CreateProgressOut(
            status="ready",
            progress=100,
            label="规划完成",
            step="finish",
            settings_applied={
                "has_coding": "coding" in plan_types,
                "plan_types": plan_types,
                "question_count": session.question_count,
            },
        )
    if session.status == "failed":
        return CreateProgressOut(
            status="failed",
            progress=0,
            label="规划失败",
            step="failed",
            detail=_read_create_failure_detail(session_id) or "规划失败或处理超时，预占的平台次数已退回，请重新创建",
        )
    progress, label, step = _read_create_progress(session_id)
    return CreateProgressOut(status="creating", progress=progress, label=label, step=step)


def _fallback_score_report() -> dict:
    return {
        "generation_status": "fallback",
        "summary": "终评模型输出异常，面试过程已保存。可稍后在网页查看本场记录。",
        "overall_score": None,
        "dimension_scores": {},
        "per_question": [],
        "strengths": [],
        "weaknesses": ["终评生成失败"],
        "suggestions": ["请到网页打开本场报告或历史记录。"],
    }


def _close_with_report(session: InterviewSession, db: Session, state, engine):
    """终评失败也要落库，避免最后一答被回滚、飞书报「处理出错」。"""
    try:
        state, report = engine.finish_interview(state)
    except Exception:
        logger.exception("finish_interview failed session=%s", session.id)
        report = _fallback_score_report()
        try:
            report = engine._sanitize_report(state, report)
        except Exception:
            logger.exception("sanitize fallback report failed session=%s", session.id)
        state.stage = "FINISHED"
    session.status = "finished"
    session.finished_at = datetime.now(timezone.utc)
    payload = json.dumps(report, ensure_ascii=False, default=str)
    existing = db.scalars(
        select(ScoreReport).where(ScoreReport.session_id == session.id)
    ).first()
    if existing is None:
        db.add(ScoreReport(session_id=session.id, report_json=payload,
                           generation_status=report.get("generation_status", "unknown")))
    else:
        existing.report_json = payload
        existing.generation_status = report.get("generation_status", "unknown")
    return state, report, "面试结束，报告已生成。"


def _advance(
    session: InterviewSession, db: Session, text: str, engine: InterviewEngine,
    *, commit: bool = True,
) -> dict:
    """推进状态机并写库。返回 {message, stage, status, finished, report}。"""
    from app.observability.trace_context import set_session_id

    set_session_id(session.id)
    state = _load_state(session)
    before_cursor = state.cursor
    report = None

    if state.stage == "INTRO":
        state, message = engine.handle_intro(state, text)
        _question_row(db, session.id, 0, state.plan[0])
    elif state.stage == "ASKING":
        state, message = engine.handle_answer(state, text)
        q = state.plan[before_cursor]
        qrow = db.scalars(
            select(Question).where(
                Question.session_id == session.id,
                Question.q_index == before_cursor,
            )
        ).first()
        if qrow is None:
            qrow = _question_row(db, session.id, before_cursor, q)
        if state.cursor == before_cursor:
            qrow.follow_up_count += 1  # 追问，题目未前进
        _answer_row(db, session.id, qrow.id, text, state.per_question[f"q{before_cursor + 1}"])
    elif state.stage in {"ASK_BACK", "SUMMARIZING"}:
        message = ""
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="面试阶段异常")

    if state.stage in {"SUMMARIZING", "ASK_BACK"}:
        state, report, message = _close_with_report(session, db, state, engine)

    _save_state(session, state)
    if commit:
        db.commit()
    try:
        from app.services.session_checkpoint import save_checkpoint

        if commit:
            save_checkpoint(session.id, _build_session_view(session, state))
    except Exception:  # noqa: BLE001  checkpoint 失败不影响主流程
        logger.debug("checkpoint save failed session_id=%s", session.id, exc_info=True)
    return {
        "message": message,
        "stage": state.stage,
        "status": session.status,
        "finished": session.status == "finished",
        "report": report,
    }


@router.post("/session/{session_id}/answer", response_model=AnswerOut)
def submit_answer(
    session_id: int,
    payload: AnswerRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AnswerOut:
    out = _submit_answer_command(db, current_user, session_id, payload)
    return AnswerOut(**out)


def _submit_answer_command(db: Session, user: User, session_id: int, payload: AnswerRequest,
                           on_token=None, on_question_ready=None) -> dict:
    def execute(session: InterviewSession) -> dict:
        if int(user.is_disabled or 0):
            raise HTTPException(403, "账号已被禁用")
        engine = _engine_for(db, user, session.id)
        if on_token is not None:
            engine = InterviewEngine(StreamingLlm(engine.llm, on_token, on_question_ready))
        return _advance(session, db, payload.text, engine, commit=False)
    out = run_operation(db, session_id, user.id, "answer", payload.model_dump(), execute)
    try:
        from app.services.session_checkpoint import save_checkpoint
        session = db.get(InterviewSession, session_id)
        out["_checkpoint_seq"] = save_checkpoint(session_id, _build_session_view(session, _load_state(session)))
    except Exception:
        logger.debug("checkpoint save failed session_id=%s", session_id, exc_info=True)
        out["_checkpoint_seq"] = 0
    return out


@router.post("/session/{session_id}/answer/stream")
def submit_answer_stream(
    session_id: int,
    payload: AnswerRequest,
    question_ready: bool = False,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> StreamingResponse:
    """SSE 流式回答接口：面试官消息逐 token 下发，结束事件带最终状态。

    事件：token（消息片段）/ question_ready（可选：已确认题面）/
    done（已保存的最终结果）/ error。
    """
    _get_owned_session(db, session_id, current_user.id)

    # 请求级 Session 不能进后台线程（SQLAlchemy 非线程安全）；只捕获标量供子线程自建连接。
    user_id = current_user.id
    password_hash_at_start = current_user.password_hash
    # Release the request's read transaction before waiting on the streaming worker.
    db.rollback()

    def event_stream():
        from app.observability.trace_context import new_trace_id, set_session_id, set_trace_id

        set_session_id(session_id)
        set_trace_id(new_trace_id())
        q: queue.Queue = queue.Queue()
        pacer = QuestionTextPacer()

        def send_visible_text(text: str):
            for piece in split_visible_text(text):
                delay = pacer.delay_before(piece)
                if delay > 0:
                    time.sleep(delay)
                yield f"event: token\ndata: {json.dumps(piece, ensure_ascii=False)}\n\n"

        def producer() -> None:
            thread_db = SessionLocal()
            try:
                sess = thread_db.get(InterviewSession, session_id)
                user = thread_db.get(User, user_id)
                if sess is None or user is None or sess.user_id != user_id:
                    q.put(("error", "会话不存在"))
                    return
                if int(user.is_disabled or 0) or user.password_hash != password_hash_at_start:
                    q.put(("error", "账号已禁用或登录已失效，请重新登录"))
                    return
                out = _submit_answer_command(
                    thread_db, user, session_id, payload,
                    lambda tok: q.put(("token", tok)),
                    (lambda text, buffered: q.put(
                        ("buffered_question" if buffered else "question_ready", text)
                    )) if question_ready else None,
                )
                q.put(("done", out))
            except Exception as e:  # noqa: BLE001  线程内异常转为 error 事件
                try:
                    thread_db.rollback()
                except Exception:  # noqa: BLE001
                    pass
                logger.exception("interview sse answer failed session_id=%s", session_id)
                q.put(("error", public_error_message(e)))
            finally:
                thread_db.close()

        threading.Thread(target=producer, daemon=True).start()
        while True:
            kind, data = q.get()
            if kind == "token" and question_ready:
                yield from send_visible_text(data)
                continue
            if kind == "buffered_question":
                for event, text in question_display_events(data):
                    if event == "token":
                        yield from send_visible_text(text)
                    else:
                        yield f"event: {event}\ndata: {json.dumps(text, ensure_ascii=False)}\n\n"
                continue
            yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"
            if kind in ("done", "error"):
                return

    return StreamingResponse(event_stream(), media_type="text/event-stream")


@router.get("/history")
def get_history(
    q: str = "",
    status: str = "",
    target_role: str = "",
    target_company: str = "",
    page: int = 1,
    page_size: int = 20,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """历史列表：支持搜索、状态、目标岗位/企业筛选与分页。"""
    page = max(1, page)
    page_size = min(max(1, page_size), 50)

    stmt = select(InterviewSession).where(InterviewSession.user_id == current_user.id)
    if status:
        stmt = stmt.where(InterviewSession.status == status)
    if target_role.strip():
        stmt = stmt.where(InterviewSession.target_role.contains(target_role.strip()))
    if target_company.strip():
        stmt = stmt.where(InterviewSession.target_company.contains(target_company.strip()))

    rows = db.scalars(stmt.order_by(InterviewSession.started_at.desc())).all()

    # 关键词搜索：模式文案 / 类型 / 岗位 / 企业
    keyword = q.strip().lower()
    if keyword:
        filtered = []
        for r in rows:
            blob = " ".join(
                [
                    r.interview_mode or "",
                    r.interview_type or "",
                    r.target_role or "",
                    r.target_company or "",
                    r.status or "",
                ]
            ).lower()
            if keyword in blob:
                filtered.append(r)
        rows = filtered

    total = len(rows)
    start = (page - 1) * page_size
    page_rows = rows[start : start + page_size]

    reported: set[int] = set()
    if page_rows:
        reported = set(
            db.scalars(
                select(ScoreReport.session_id).where(
                    ScoreReport.session_id.in_([r.id for r in page_rows])
                )
            ).all()
        )

    items = [
        {
            "session_id": r.id,
            "mode": r.interview_mode,
            "type": r.interview_type,
            "status": r.status,
            "started_at": r.started_at.isoformat(),
            "finished_at": r.finished_at.isoformat() if r.finished_at else None,
            "rounds_used": r.rounds_used,
            "question_count": r.question_count,
            "has_report": r.id in reported,
            "target_role": getattr(r, "target_role", "") or "",
            "target_company": getattr(r, "target_company", "") or "",
        }
        for r in page_rows
    ]
    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/growth")
def get_growth(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """成长曲线：聚合历史报告。不写入面试上下文，仅供复盘。"""
    from app.services.growth import build_growth_timeline

    sessions = db.scalars(
        select(InterviewSession)
        .where(
            InterviewSession.user_id == current_user.id,
            InterviewSession.status == "finished",
        )
        .order_by(InterviewSession.started_at.asc())
        .limit(50)
    ).all()
    if not sessions:
        return {
            "session_count": 0,
            "points": [],
            "comparisons": [],
            "recurring_gaps": [],
            "dimension_progress": [],
            "recency_dimensions": {},
            "skill_tags": [],
            "practice_suggestions": [
                {
                    "id": "default:full",
                    "kind": "default",
                    "title": "开始第一场独立全流程",
                    "reason": "主路径：完整模拟面试，不依赖历史记忆",
                    "interview_mode": "full",
                    "interview_type": "full",
                    "practice_focus": "",
                    "priority": 1,
                }
            ],
            "summary": {
                "first_overall": None,
                "latest_overall": None,
                "total_delta": None,
                "readiness": None,
                "primary_role": "",
                "trend": "insufficient",
            },
        }

    reports = {
        r.session_id: r
        for r in db.scalars(
            select(ScoreReport).where(
                ScoreReport.session_id.in_([s.id for s in sessions])
            )
        ).all()
    }
    rows = []
    for s in sessions:
        report_row = reports.get(s.id)
        if report_row is None:
            continue
        try:
            report = json.loads(report_row.report_json)
        except Exception:
            continue
        rows.append(
            {
                "session_id": s.id,
                "mode": s.interview_mode,
                "type": s.interview_type,
                "target_role": getattr(s, "target_role", "") or "",
                "started_at": s.started_at.isoformat() if s.started_at else None,
                "finished_at": s.finished_at.isoformat() if s.finished_at else None,
                "report": report,
            }
        )
    return build_growth_timeline(rows)


@router.post("/growth/insight")
def growth_insight(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """可选 AI 成长解读（当场生成，不推通知、不进面试记忆）。"""
    from app.services.growth import build_growth_insight, build_growth_timeline

    assert_platform_allowed(db, current_user)
    # 复用 get_growth 逻辑
    data = get_growth(current_user=current_user, db=db)
    if data.get("session_count", 0) < 1:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="暂无报告可解读")
    try:
        insight = build_growth_insight(data)
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="成长解读生成失败，请稍后重试"
        )
    return {"insight": insight}

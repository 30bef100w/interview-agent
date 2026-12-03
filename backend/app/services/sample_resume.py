"""A bundled fictional resume; confirmation creates an account-owned copy."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Resume

BUNDLED_DIR = Path(__file__).resolve().parents[2] / "bundled"
UPLOAD_DIR = Path(__file__).resolve().parents[2] / "data" / "uploads"


def sample_resume_data() -> dict:
    data = json.loads((BUNDLED_DIR / "default-resume.json").read_text(encoding="utf-8"))
    if hashlib.sha256((BUNDLED_DIR / "default-resume.pdf").read_bytes()).hexdigest() != data["source_sha256"]:
        raise ValueError("sample resume PDF and profile do not match")
    return data


def ensure_sample_resume(db: Session, user_id: int) -> Resume:
    query = select(Resume).where(
        Resume.user_id == user_id, Resume.is_sample == 1, Resume.deleted_at.is_(None),
    )
    existing = db.scalar(query)
    if existing is not None:
        return existing

    data = sample_resume_data()
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
    path.write_bytes((BUNDLED_DIR / "default-resume.pdf").read_bytes())
    resume = Resume(
        user_id=user_id, filename=data["filename"], stored_path=path.name,
        is_sample=1, raw_text=data["raw_text"],
        profile_json=json.dumps(data["profile"], ensure_ascii=False),
    )
    try:
        db.add(resume)
        db.commit()
    except IntegrityError:
        db.rollback()
        path.unlink(missing_ok=True)
        existing = db.scalar(query)
        if existing is not None:
            return existing
        raise
    except Exception:
        db.rollback()
        path.unlink(missing_ok=True)
        raise
    db.refresh(resume)
    return resume

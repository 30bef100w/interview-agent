from datetime import datetime, timezone

from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class DailyQuestion(Base):
    """每日一题缓存：全站同一天同一道，避免重复调用模型审核。"""

    __tablename__ = "daily_questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[str] = mapped_column(String(10), unique=True, index=True)
    question_id: Mapped[str] = mapped_column(String(160), default="")
    text: Mapped[str] = mapped_column(Text)
    answer: Mapped[str] = mapped_column(Text, default="")
    company_id: Mapped[str] = mapped_column(String(32), default="")
    company_name: Mapped[str] = mapped_column(String(64), default="")
    roles: Mapped[str] = mapped_column(String(160), default="")
    difficulty: Mapped[int] = mapped_column(Integer, default=3)
    review: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(
        DateTime, default=lambda: datetime.now(timezone.utc)
    )
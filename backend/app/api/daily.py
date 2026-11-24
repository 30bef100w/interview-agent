from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.db import get_db
from app.models.user import User
from app.services.daily_question import get_daily_question

router = APIRouter(prefix="/api/daily", tags=["daily"])


@router.get("/question")
def daily_question(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    return get_daily_question(db)
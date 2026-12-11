from datetime import date, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models.intelligence import Insight
from app.models.user import User
from app.services.insights_engine import generate_explainable_insights

router = APIRouter(prefix="/insights", tags=["insights"])


class InsightResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    insight_type: str
    severity: str
    title: str
    summary: str
    evidence_json: dict
    period_start: date | None
    period_end: date | None
    is_dismissed: bool
    created_at: datetime


@router.get("", response_model=list[InsightResponse])
def list_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InsightResponse]:
    is_demo = current_user.active_data_mode == "demo"
    rows = list(
        db.scalars(
            select(Insight)
            .where(
                Insight.user_id == current_user.id,
                Insight.is_demo == is_demo,
                Insight.is_dismissed.is_(False),
            )
            .order_by(Insight.created_at.desc())
        ).all()
    )
    if not rows:
        rows = generate_explainable_insights(db, current_user)
    return [InsightResponse.model_validate(r) for r in rows]


@router.post("/refresh", response_model=list[InsightResponse])
def refresh_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[InsightResponse]:
    rows = generate_explainable_insights(db, current_user)
    return [InsightResponse.model_validate(r) for r in rows]


@router.patch("/{insight_id}/dismiss", status_code=status.HTTP_204_NO_CONTENT)
def dismiss_insight(
    insight_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    is_demo = current_user.active_data_mode == "demo"
    row = db.scalar(
        select(Insight).where(
            Insight.id == insight_id,
            Insight.user_id == current_user.id,
            Insight.is_demo == is_demo,
        )
    )
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Insight not found")
    row.is_dismissed = True
    db.commit()

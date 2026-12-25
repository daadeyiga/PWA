import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, DateTime, Integer, Numeric, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class DailyReview(Base):
    __tablename__ = "daily_reviews"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, server_default=text("gen_random_uuid()"))
    user_id: Mapped[uuid.UUID]
    review_date: Mapped[date] = mapped_column(Date)
    provisional: Mapped[bool] = mapped_column(Boolean, server_default="false")
    tasks_total: Mapped[int] = mapped_column(Integer, server_default="0")
    tasks_completed: Mapped[int] = mapped_column(Integer, server_default="0")
    work_minutes: Mapped[int] = mapped_column(Integer, server_default="0")
    break_minutes: Mapped[int] = mapped_column(Integer, server_default="0")
    planned_minutes: Mapped[int] = mapped_column(Integer, server_default="0")
    score: Mapped[Decimal | None] = mapped_column(Numeric(5, 2))
    score_breakdown: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    weights_used: Mapped[dict] = mapped_column(JSONB, server_default="{}")
    formula_version: Mapped[int] = mapped_column(Integer, server_default="1")
    observations: Mapped[list] = mapped_column(JSONB, server_default="[]")
    reflection: Mapped[str | None] = mapped_column(Text)
    generated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))

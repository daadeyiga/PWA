from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class ReviewOut(BaseModel):
    review_date: date
    provisional: bool
    tasks_total: int
    tasks_completed: int
    work_minutes: int
    break_minutes: int
    planned_minutes: int
    score: float | None
    score_breakdown: dict[str, Any]
    weights_used: dict[str, float]
    formula_version: int
    observations: list[str]
    reflection: str | None
    generated_at: datetime
    updated_at: datetime


class ReflectionIn(BaseModel):
    reflection: str | None = Field(default=None, max_length=5000)


class DayStat(BaseModel):
    date: date
    work_minutes: int
    planned_minutes: int
    tasks_completed: int
    score: float | None
    tasks_total: int | None = None


class CategoryStat(BaseModel):
    name: str
    color: str
    minutes: int


class Totals(BaseModel):
    work_minutes: int
    planned_minutes: int
    tasks_completed: int
    active_days: int
    avg_work_minutes_per_active_day: int
    avg_score: float | None
    best_day: DayStat | None


class SummaryOut(BaseModel):
    days: list[DayStat]
    categories: list[CategoryStat]
    totals: Totals

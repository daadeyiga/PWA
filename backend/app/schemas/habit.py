import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints, field_validator

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


def _clean_days(days: list[int]) -> list[int]:
    if not days:
        raise ValueError("Pick at least one day")
    if any(d < 1 or d > 7 for d in days):
        raise ValueError("Days are numbered 1 (Monday) to 7 (Sunday)")
    return sorted(set(days))


class HabitCreate(BaseModel):
    name: Name
    category_id: uuid.UUID | None = None
    schedule_days: list[int] = [1, 2, 3, 4, 5, 6, 7]

    _days = field_validator("schedule_days")(_clean_days)


class HabitUpdate(BaseModel):
    name: Name | None = None
    category_id: uuid.UUID | None = None
    schedule_days: list[int] | None = None

    @field_validator("schedule_days")
    @classmethod
    def _days(cls, v):
        return None if v is None else _clean_days(v)


class LogRequest(BaseModel):
    status: Literal["done", "skipped"] = "done"


class DayCell(BaseModel):
    date: date
    state: str


class HabitOut(BaseModel):
    id: uuid.UUID
    name: str
    category_id: uuid.UUID | None
    category_name: str | None
    category_color: str | None
    schedule_days: list[int]
    archived_at: datetime | None
    streak: int
    best_streak: int
    rate_30: float | None  # 0 to 1, None when nothing was due
    today: str
    week: list[DayCell]  # the last 7 days, oldest first, ending today


class HeatDay(BaseModel):
    date: date
    due: int
    done: int

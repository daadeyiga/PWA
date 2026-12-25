import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Metric = Literal["tasks_completed", "hours_logged", "habit_completions"]
MAX_SPAN_DAYS = 3660
MAX_TARGET = Decimal("100000")


class GoalCreate(BaseModel):
    title: Title
    metric_type: Metric
    target_value: Decimal = Field(gt=0, le=MAX_TARGET, decimal_places=2)
    start_date: date
    end_date: date
    category_id: uuid.UUID | None = None
    habit_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def check(self):
        check_goal(self.metric_type, self.target_value, self.start_date, self.end_date, self.category_id, self.habit_id)
        return self


class GoalUpdate(BaseModel):
    # the metric cannot change once a goal exists: make a new goal instead
    title: Title | None = None
    target_value: Decimal | None = Field(default=None, gt=0, le=MAX_TARGET, decimal_places=2)
    start_date: date | None = None
    end_date: date | None = None
    category_id: uuid.UUID | None = None
    habit_id: uuid.UUID | None = None


def check_goal(metric, target, start, end, category_id, habit_id) -> None:
    if end < start:
        raise ValueError("The end date cannot be before the start date")
    if (end - start).days + 1 > MAX_SPAN_DAYS:
        raise ValueError("A goal can last at most 10 years")
    if metric != "hours_logged" and target != target.to_integral_value():
        raise ValueError("The target must be a whole number for this kind of goal")
    if habit_id is not None and metric != "habit_completions":
        raise ValueError("Only habit goals can be tied to a habit")


class LinkedTask(BaseModel):
    id: uuid.UUID
    title: str
    status: str
    category_color: str


class GoalOut(BaseModel):
    id: uuid.UUID
    title: str
    metric_type: str
    target_value: float
    start_date: date
    end_date: date
    category_id: uuid.UUID | None
    category_name: str | None
    habit_id: uuid.UUID | None
    habit_name: str | None
    archived_at: datetime | None
    period: Literal["daily", "weekly", "monthly", "long_term"]
    status: Literal["in_progress", "completed", "overdue"]
    current_value: float  # hours for hours goals, a count otherwise
    percent: int  # can pass 100
    remaining: float
    days_left: int
    per_day_needed: float | None  # remaining / days_left while the goal is still open


class GoalDetail(GoalOut):
    linked_tasks: list[LinkedTask]

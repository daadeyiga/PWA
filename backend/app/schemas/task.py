import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=5000)]
Priority = Literal["low", "medium", "high"]
Status = Literal["todo", "in_progress", "completed", "cancelled"]
Minutes = Annotated[int, "minutes"]


class TaskCreate(BaseModel):
    title: Title
    category_id: uuid.UUID
    notes: Notes | None = None
    priority: Priority = "medium"
    estimate_minutes: int | None = None
    due_date: date | None = None

    def model_post_init(self, _ctx) -> None:
        check_estimate(self.estimate_minutes)


class TaskUpdate(BaseModel):
    title: Title | None = None
    category_id: uuid.UUID | None = None
    notes: Notes | None = None
    priority: Priority | None = None
    estimate_minutes: int | None = None
    due_date: date | None = None

    def model_post_init(self, _ctx) -> None:
        check_estimate(self.estimate_minutes)


def check_estimate(value: int | None) -> None:
    if value is not None and not (1 <= value <= 1440):
        raise ValueError("estimate_minutes must be between 1 and 1440")


class TaskOut(BaseModel):
    id: uuid.UUID
    title: str
    notes: str | None
    priority: str
    status: str
    estimate_minutes: int | None
    due_date: date | None
    completed_at: datetime | None
    category_id: uuid.UUID
    category_name: str
    category_color: str
    is_overdue: bool
    created_at: datetime
    updated_at: datetime


class TaskEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    data: dict
    created_at: datetime


class TaskDetail(TaskOut):
    events: list[TaskEventOut]

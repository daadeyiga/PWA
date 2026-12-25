import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class StartRequest(BaseModel):
    task_id: uuid.UUID


class StopRequest(BaseModel):
    complete: bool = False  # also mark the task as done


class TrackedTask(BaseModel):
    id: uuid.UUID
    title: str
    category_id: uuid.UUID
    category_name: str
    category_color: str
    estimate_minutes: int | None


class TrackingState(BaseModel):
    state: Literal["idle", "working", "break"]
    # The browser compares this with its own clock once, so the timer does not depend on the PC clock being right.
    server_now: datetime
    task: TrackedTask | None = None
    segment_started_at: datetime | None = None  # start of the running work stretch, or of the break
    task_worked_seconds: int = 0  # all time on this task, including the running stretch
    today_worked_seconds: int = 0


class SessionOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    task_title: str
    category_name: str
    category_color: str
    started_at: datetime
    ended_at: datetime | None
    seconds: int
    break_seconds: int

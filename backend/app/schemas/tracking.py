import uuid
from datetime import datetime
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field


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
    source: Literal["live", "manual"] = "live"
    note: str | None = None


class ManualSessionIn(BaseModel):
    task_id: uuid.UUID
    started_at: AwareDatetime
    ended_at: AwareDatetime
    note: str | None = Field(default=None, max_length=500)


class ManualSessionPatch(BaseModel):
    task_id: uuid.UUID | None = None
    started_at: AwareDatetime | None = None
    ended_at: AwareDatetime | None = None
    note: str | None = Field(default=None, max_length=500)

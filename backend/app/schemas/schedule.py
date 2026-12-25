import uuid
from datetime import datetime, timedelta

from pydantic import BaseModel, model_validator

MAX_BLOCK = timedelta(hours=24)


def _aware(value: datetime | None) -> None:
    if value is not None and value.tzinfo is None:
        raise ValueError("Times must include a time zone, for example 2026-12-24T09:00:00+01:00")


class ScheduleCreate(BaseModel):
    task_id: uuid.UUID
    start_at: datetime
    # if left out, the block lasts as long as the task estimate, or 60 minutes
    end_at: datetime | None = None

    @model_validator(mode="after")
    def check(self):
        _aware(self.start_at)
        _aware(self.end_at)
        if self.end_at is not None:
            _check_span(self.start_at, self.end_at)
        return self


class ScheduleUpdate(BaseModel):
    start_at: datetime
    end_at: datetime

    @model_validator(mode="after")
    def check(self):
        _aware(self.start_at)
        _aware(self.end_at)
        _check_span(self.start_at, self.end_at)
        return self


def _check_span(start: datetime, end: datetime) -> None:
    if end <= start:
        raise ValueError("The end must be after the start")
    if end - start > MAX_BLOCK:
        raise ValueError("A block can be at most 24 hours long")


class ScheduleOut(BaseModel):
    id: uuid.UUID
    task_id: uuid.UUID
    task_title: str
    task_status: str
    category_color: str
    start_at: datetime
    end_at: datetime
    original_start_at: datetime
    original_end_at: datetime
    # ids of other blocks in the result that overlap this one (the planner warns about these)
    conflicts: list[uuid.UUID]

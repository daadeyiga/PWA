import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import user_timezone
from app.models.category import Category
from app.models.schedule import TaskSchedule
from app.models.task import OPEN_STATUSES, Task
from app.services.tasks import record_event

DEFAULT_MINUTES = 60


def _out_rows(db: Session, rows: list[tuple[TaskSchedule, Task, Category]]) -> list[dict]:
    out = []
    for s, t, c in rows:
        conflicts = [o.id for o, _, _ in rows if o.id != s.id and o.start_at < s.end_at and s.start_at < o.end_at]
        out.append(
            {
                "id": s.id,
                "task_id": s.task_id,
                "task_title": t.title,
                "task_status": t.status,
                "category_color": c.color,
                "start_at": s.start_at,
                "end_at": s.end_at,
                "original_start_at": s.original_start_at,
                "original_end_at": s.original_end_at,
                "conflicts": conflicts,
            }
        )
    return out


def _select():
    return (
        select(TaskSchedule, Task, Category)
        .join(Task, (Task.id == TaskSchedule.task_id) & (Task.user_id == TaskSchedule.user_id))
        .join(Category, Category.id == Task.category_id)
        .where(Task.deleted_at.is_(None))
    )


def list_schedules(db: Session, day_from: date, day_to: date) -> list[dict]:
    if day_to < day_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' must not be before 'from'")
    if (day_to - day_from).days > 62:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ask for at most about two months at a time")
    tz = user_timezone(db)
    start = datetime.combine(day_from, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    query = (
        _select()
        .where(TaskSchedule.start_at < end, TaskSchedule.end_at > start)
        .order_by(TaskSchedule.start_at, TaskSchedule.id)
    )
    return _out_rows(db, [tuple(r) for r in db.execute(query)])


def _one(db: Session, schedule_id: uuid.UUID) -> dict:
    """One block, with conflicts worked out against everything that overlaps it."""
    row = db.execute(_select().where(TaskSchedule.id == schedule_id)).first()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Block not found")
    s = row[0]
    near = db.execute(_select().where(TaskSchedule.start_at < s.end_at, TaskSchedule.end_at > s.start_at))
    result = _out_rows(db, [tuple(r) for r in near])
    return next(r for r in result if r["id"] == schedule_id)


def _get_schedule(db: Session, schedule_id: uuid.UUID) -> TaskSchedule:
    s = db.get(TaskSchedule, schedule_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Block not found")
    return s


def create_schedule(db: Session, task_id: uuid.UUID, start_at: datetime, end_at: datetime | None) -> dict:
    task = db.get(Task, task_id)
    if task is None or task.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    if task.status not in OPEN_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only open tasks can be planned")
    if end_at is None:
        end_at = start_at + timedelta(minutes=task.estimate_minutes or DEFAULT_MINUTES)
    block = TaskSchedule(
        user_id=task.user_id,
        task_id=task.id,
        start_at=start_at,
        end_at=end_at,
        original_start_at=start_at,
        original_end_at=end_at,
    )
    db.add(block)
    record_event(db, task, "scheduled", {"start_at": start_at, "end_at": end_at})
    db.commit()
    return _one(db, block.id)


def move_schedule(db: Session, schedule_id: uuid.UUID, start_at: datetime, end_at: datetime) -> dict:
    block = _get_schedule(db, schedule_id)
    task = db.get(Task, block.task_id)
    if task is None or task.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Block not found")
    if (block.start_at, block.end_at) != (start_at, end_at):
        block.start_at, block.end_at = start_at, end_at  # the original plan stays as it was
        record_event(db, task, "rescheduled", {"start_at": start_at, "end_at": end_at})
        db.commit()
    return _one(db, block.id)


def delete_schedule(db: Session, schedule_id: uuid.UUID) -> None:
    block = _get_schedule(db, schedule_id)
    task = db.get(Task, block.task_id)
    if task is not None:
        record_event(db, task, "unscheduled", {"start_at": block.start_at})
    db.delete(block)
    db.commit()

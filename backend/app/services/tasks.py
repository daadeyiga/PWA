import uuid
from datetime import date, datetime, timezone

from fastapi import HTTPException, status
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from app.core.time import user_today
from app.models.category import Category
from app.models.task import OPEN_STATUSES, Task, TaskEvent

SORTS = {
    "due_date": Task.due_date,
    "created_at": Task.created_at,
    "title": func.lower(Task.title),
    "priority": case((Task.priority == "low", 1), (Task.priority == "medium", 2), else_=3),
}


def _jsonable(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, uuid.UUID):
        return str(value)
    return value


def record_event(db: Session, task: Task, event_type: str, data: dict | None = None) -> None:
    db.add(
        TaskEvent(
            user_id=task.user_id,
            task_id=task.id,
            event_type=event_type,
            data={k: _jsonable(v) for k, v in (data or {}).items()},
            # now() is the same for a whole transaction; this keeps events in the order they happened
            created_at=func.clock_timestamp(),
        )
    )


def _as_out(task: Task, category: Category, today: date) -> dict:
    return {
        "id": task.id,
        "title": task.title,
        "notes": task.notes,
        "priority": task.priority,
        "status": task.status,
        "estimate_minutes": task.estimate_minutes,
        "due_date": task.due_date,
        "completed_at": task.completed_at,
        "category_id": task.category_id,
        "category_name": category.name,
        "category_color": category.color,
        "is_overdue": bool(task.due_date and task.due_date < today and task.status in OPEN_STATUSES),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


def _get_task(db: Session, task_id: uuid.UUID) -> Task:
    task = db.get(Task, task_id)  # row level security hides other users' rows
    if task is None or task.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


def _active_category(db: Session, category_id: uuid.UUID) -> Category:
    category = db.get(Category, category_id)
    if category is None or category.archived_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active category")
    return category


def _out(db: Session, task: Task) -> dict:
    return _as_out(task, db.get(Category, task.category_id), user_today(db))


def list_tasks(
    db: Session,
    statuses: list[str] | None,
    category_id: uuid.UUID | None,
    q: str | None,
    due_from: date | None,
    due_to: date | None,
    overdue: bool,
    sort: str,
    descending: bool,
    limit: int,
    offset: int,
) -> list[dict]:
    today = user_today(db)
    query = (
        select(Task, Category)
        .join(Category, Category.id == Task.category_id)
        .where(Task.deleted_at.is_(None))
    )
    if statuses:
        query = query.where(Task.status.in_(statuses))
    if category_id:
        query = query.where(Task.category_id == category_id)
    if q:
        pattern = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        query = query.where(or_(Task.title.ilike(pattern, escape="\\"), Task.notes.ilike(pattern, escape="\\")))
    if due_from:
        query = query.where(Task.due_date >= due_from)
    if due_to:
        query = query.where(Task.due_date <= due_to)
    if overdue:
        query = query.where(Task.due_date < today, Task.status.in_(OPEN_STATUSES))

    column = SORTS[sort]
    order = column.desc() if descending else column.asc()
    # tasks without a due date go last, then newest first as a stable tiebreak
    query = query.order_by(order.nulls_last(), Task.created_at.desc(), Task.id).limit(limit).offset(offset)
    return [_as_out(t, c, today) for t, c in db.execute(query)]


def create_task(db: Session, user_id: str, data: dict) -> dict:
    _active_category(db, data["category_id"])
    task = Task(user_id=uuid.UUID(user_id), **data)
    db.add(task)
    db.flush()
    record_event(db, task, "created", {"title": task.title})
    db.commit()
    db.refresh(task)
    return _out(db, task)


def get_task(db: Session, task_id: uuid.UUID) -> dict:
    task = _get_task(db, task_id)
    events = db.scalars(
        select(TaskEvent).where(TaskEvent.task_id == task.id).order_by(TaskEvent.created_at.desc(), TaskEvent.id)
    ).all()
    out = _out(db, task)
    out["events"] = [
        {"id": e.id, "event_type": e.event_type, "data": e.data, "created_at": e.created_at} for e in events
    ]
    return out


def update_task(db: Session, task_id: uuid.UUID, changes: dict) -> dict:
    task = _get_task(db, task_id)
    if changes.get("category_id") is not None and changes["category_id"] != task.category_id:
        _active_category(db, changes["category_id"])
    for required in ("title", "category_id", "priority"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{required} cannot be empty")

    diff = {}
    for field, new in changes.items():
        old = getattr(task, field)
        if old != new:
            diff[field] = {"from": _jsonable(old), "to": _jsonable(new)}
            setattr(task, field, new)
    if diff:
        record_event(db, task, "updated", diff)
        db.commit()
        db.refresh(task)
    return _out(db, task)


def _stop_tracking(db: Session, task: Task) -> None:
    from app.services.tracking import end_tracking_for_task  # imported here: tracking imports this module

    end_tracking_for_task(db, task)


def _transition(db: Session, task_id: uuid.UUID, allowed_from: tuple, to: str, event: str, problem: str) -> dict:
    task = _get_task(db, task_id)
    if task.status == to:
        return _out(db, task)  # doing it twice is fine
    if task.status not in allowed_from:
        raise HTTPException(status.HTTP_409_CONFLICT, problem)
    before = task.status
    if to in ("completed", "cancelled"):
        _stop_tracking(db, task)
    task.status = to
    task.completed_at = datetime.now(timezone.utc) if to == "completed" else None
    record_event(db, task, event, {"from": before})
    db.commit()
    db.refresh(task)
    return _out(db, task)


def complete_task(db: Session, task_id: uuid.UUID) -> dict:
    return _transition(db, task_id, OPEN_STATUSES, "completed", "completed", "A cancelled task must be reopened first")


def cancel_task(db: Session, task_id: uuid.UUID) -> dict:
    return _transition(db, task_id, OPEN_STATUSES, "cancelled", "cancelled", "Only open tasks can be cancelled")


def reopen_task(db: Session, task_id: uuid.UUID) -> dict:
    return _transition(db, task_id, ("completed", "cancelled"), "todo", "reopened", "Only finished tasks can be reopened")


def delete_task(db: Session, task_id: uuid.UUID) -> None:
    task = _get_task(db, task_id)
    _stop_tracking(db, task)
    task.deleted_at = datetime.now(timezone.utc)
    record_event(db, task, "deleted", {"title": task.title})
    db.commit()

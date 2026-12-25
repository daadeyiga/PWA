import uuid
from datetime import date, datetime, time, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import func, literal, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.time import user_timezone
from app.models.category import Category
from app.models.task import OPEN_STATUSES, Task
from app.models.tracking import BreakSession, TaskSession
from app.services import tasks as task_service

CONFLICT_CODES = {"23P01", "23505"}  # overlap / second open session


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _after(start: datetime, now: datetime) -> datetime:
    """A segment must end after it started, even if two calls land within the same microsecond."""
    return now if now > start else start + timedelta(microseconds=1)


def _commit(db: Session) -> None:
    try:
        db.commit()
    except DBAPIError as e:
        db.rollback()
        if getattr(e.orig, "sqlstate", None) in CONFLICT_CODES:
            raise HTTPException(status.HTTP_409_CONFLICT, "Something else is already being tracked. Reload and try again") from e
        raise


def _open_session(db: Session, lock: bool = False) -> TaskSession | None:
    q = select(TaskSession).where(TaskSession.ended_at.is_(None))
    return db.scalars(q.with_for_update() if lock else q).first()


def _open_break(db: Session, lock: bool = False) -> BreakSession | None:
    q = select(BreakSession).where(BreakSession.ended_at.is_(None))
    return db.scalars(q.with_for_update() if lock else q).first()


def _seconds(start_col, end_col, now: datetime):
    return func.coalesce(func.sum(func.extract("epoch", func.coalesce(end_col, literal(now)) - start_col)), 0)


def _task_seconds(db: Session, task_id: uuid.UUID, now: datetime) -> int:
    q = select(_seconds(TaskSession.started_at, TaskSession.ended_at, now)).where(TaskSession.task_id == task_id)
    return int(db.scalar(q))


def _today_seconds(db: Session, now: datetime) -> int:
    tz = user_timezone(db)
    local = now.astimezone(tz).date()
    start = datetime.combine(local, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(local + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    clipped_start = func.greatest(TaskSession.started_at, literal(start))
    clipped_end = func.least(func.coalesce(TaskSession.ended_at, literal(now)), literal(end))
    q = select(func.coalesce(func.sum(func.extract("epoch", clipped_end - clipped_start)), 0)).where(
        TaskSession.started_at < end, func.coalesce(TaskSession.ended_at, literal(now)) > start
    )
    return int(db.scalar(q))


def _tracked(db: Session, task_id: uuid.UUID) -> dict:
    row = db.execute(
        select(Task, Category).join(Category, Category.id == Task.category_id).where(Task.id == task_id)
    ).one()
    t, c = row
    return {
        "id": t.id,
        "title": t.title,
        "category_id": c.id,
        "category_name": c.name,
        "category_color": c.color,
        "estimate_minutes": t.estimate_minutes,
    }


def get_state(db: Session, now: datetime | None = None) -> dict:
    now = now or _now()
    session, brk = _open_session(db), _open_break(db)
    base = {"server_now": now, "today_worked_seconds": _today_seconds(db, now)}
    if session:
        return {
            **base,
            "state": "working",
            "task": _tracked(db, session.task_id),
            "segment_started_at": session.started_at,
            "task_worked_seconds": _task_seconds(db, session.task_id, now),
        }
    if brk:
        return {
            **base,
            "state": "break",
            "task": _tracked(db, brk.task_id),
            "segment_started_at": brk.started_at,
            "task_worked_seconds": _task_seconds(db, brk.task_id, now),
        }
    return {**base, "state": "idle"}


def start(db: Session, task_id: uuid.UUID) -> dict:
    if _open_session(db) or _open_break(db):
        raise HTTPException(status.HTTP_409_CONFLICT, "Already tracking. Stop the current task first")
    task = db.get(Task, task_id)
    if task is None or task.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    if task.status not in OPEN_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only open tasks can be tracked")
    now = _now()
    db.add(TaskSession(user_id=task.user_id, task_id=task.id, category_id=task.category_id, started_at=now))
    if task.status == "todo":
        task.status = "in_progress"
    task_service.record_event(db, task, "started")
    _commit(db)
    return get_state(db)


def pause(db: Session) -> dict:
    session = _open_session(db, lock=True)
    if session is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing is running")
    now = _after(session.started_at, _now())
    session.ended_at = now
    db.flush()
    db.add(BreakSession(user_id=session.user_id, task_id=session.task_id, task_session_id=session.id, started_at=now))
    task = db.get(Task, session.task_id)
    task_service.record_event(db, task, "paused")
    _commit(db)
    return get_state(db)


def resume(db: Session) -> dict:
    brk = _open_break(db, lock=True)
    if brk is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Not on a break")
    task = db.get(Task, brk.task_id)
    if task is None or task.deleted_at is not None or task.status not in OPEN_STATUSES:
        raise HTTPException(status.HTTP_409_CONFLICT, "This task is no longer open")
    now = _after(brk.started_at, _now())
    brk.ended_at = now
    db.flush()
    db.add(TaskSession(user_id=task.user_id, task_id=task.id, category_id=task.category_id, started_at=now))
    task_service.record_event(db, task, "resumed")
    _commit(db)
    return get_state(db)


def end_tracking_for_task(db: Session, task: Task) -> bool:
    """Closes whatever is running on this task. Does not commit: the caller does."""
    ended = False
    session, brk = _open_session(db, lock=True), _open_break(db, lock=True)
    now = _now()
    if session is not None and session.task_id == task.id:
        session.ended_at = _after(session.started_at, now)
        ended = True
    if brk is not None and brk.task_id == task.id:
        brk.ended_at = _after(brk.started_at, now)
        ended = True
    if ended:
        db.flush()
        task_service.record_event(db, task, "stopped")
    return ended


def stop(db: Session, complete: bool) -> dict:
    session, brk = _open_session(db, lock=True), _open_break(db, lock=True)
    current = session or brk
    if current is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Nothing is being tracked")
    task = db.get(Task, current.task_id)
    end_tracking_for_task(db, task)
    if complete:
        task_service.complete_task(db, task.id)  # commits
    else:
        _commit(db)
    return get_state(db)


def list_sessions(db: Session, day_from: date, day_to: date) -> list[dict]:
    if day_to < day_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' must not be before 'from'")
    if (day_to - day_from).days > 62:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ask for at most about two months at a time")
    tz = user_timezone(db)
    start = datetime.combine(day_from, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    now = _now()
    rows = db.execute(
        select(TaskSession, Task, Category)
        .join(Task, (Task.id == TaskSession.task_id) & (Task.user_id == TaskSession.user_id))
        .join(Category, Category.id == TaskSession.category_id)  # the category at the time of the work
        .where(TaskSession.started_at < end, func.coalesce(TaskSession.ended_at, literal(now)) > start)
        .order_by(TaskSession.started_at.desc(), TaskSession.id)
    ).all()
    breaks = dict(
        db.execute(
            select(BreakSession.task_session_id, _seconds(BreakSession.started_at, BreakSession.ended_at, now))
            .where(BreakSession.task_session_id.in_([s.id for s, _, _ in rows]))
            .group_by(BreakSession.task_session_id)
        ).all()
    )
    return [
        {
            "id": s.id,
            "task_id": s.task_id,
            "task_title": t.title,
            "category_name": c.name,
            "category_color": c.color,
            "started_at": s.started_at,
            "ended_at": s.ended_at,
            "seconds": int(((s.ended_at or now) - s.started_at).total_seconds()),
            "break_seconds": int(breaks.get(s.id, 0)),
        }
        for s, t, c in rows
    ]

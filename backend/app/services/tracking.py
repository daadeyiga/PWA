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


def _commit(db: Session, message: str = "Something else is already being tracked. Reload and try again") -> None:
    try:
        db.commit()
    except DBAPIError as e:
        db.rollback()
        if getattr(e.orig, "sqlstate", None) in CONFLICT_CODES:
            raise HTTPException(status.HTTP_409_CONFLICT, message) from e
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


def list_sessions(
    db: Session,
    day_from: date,
    day_to: date,
    category_id: uuid.UUID | None = None,
    task_id: uuid.UUID | None = None,
    source: str | None = None,
) -> list[dict]:
    if day_to < day_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' must not be before 'from'")
    if (day_to - day_from).days > 62:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ask for at most about two months at a time")
    tz = user_timezone(db)
    start = datetime.combine(day_from, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(day_to + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    now = _now()
    q = (
        select(TaskSession, Task, Category)
        .join(Task, (Task.id == TaskSession.task_id) & (Task.user_id == TaskSession.user_id))
        .join(Category, Category.id == TaskSession.category_id)  # the category at the time of the work
        .where(TaskSession.started_at < end, func.coalesce(TaskSession.ended_at, literal(now)) > start)
        .order_by(TaskSession.started_at.desc(), TaskSession.id)
    )
    if category_id:
        q = q.where(TaskSession.category_id == category_id)
    if task_id:
        q = q.where(TaskSession.task_id == task_id)
    if source in ("live", "manual"):
        q = q.where(TaskSession.source == source)
    rows = db.execute(q).all()
    breaks = dict(
        db.execute(
            select(BreakSession.task_session_id, _seconds(BreakSession.started_at, BreakSession.ended_at, now))
            .where(BreakSession.task_session_id.in_([s.id for s, _, _ in rows]))
            .group_by(BreakSession.task_session_id)
        ).all()
    )
    return [_session_out(s, t, c, int(breaks.get(s.id, 0)), now) for s, t, c in rows]


def _session_out(s: TaskSession, t: Task, c: Category, break_seconds: int, now: datetime) -> dict:
    return {
        "id": s.id,
        "task_id": s.task_id,
        "task_title": t.title,
        "category_name": c.name,
        "category_color": c.color,
        "started_at": s.started_at,
        "ended_at": s.ended_at,
        "seconds": int(((s.ended_at or now) - s.started_at).total_seconds()),
        "break_seconds": break_seconds,
        "source": s.source,
        "note": s.note,
    }


# ---- manual entries ----
MAX_MANUAL_HOURS = 16


def _check_manual_times(start: datetime, end: datetime) -> None:
    if end <= start:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The end must be after the start")
    if end - start < timedelta(minutes=1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "An entry must be at least one minute long")
    if end > _now() + timedelta(minutes=1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A manual entry cannot end in the future")
    if end - start > timedelta(hours=MAX_MANUAL_HOURS):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"A single entry can be at most {MAX_MANUAL_HOURS} hours")


def _usable_task(db: Session, task_id: uuid.UUID) -> Task:
    task = db.get(Task, task_id)
    if task is None or task.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    return task


def _manual_session(db: Session, session_id: uuid.UUID) -> TaskSession:
    s = db.get(TaskSession, session_id)
    if s is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Entry not found")
    if s.source != "manual":
        raise HTTPException(status.HTTP_409_CONFLICT, "Only manual entries can be changed. Live sessions are a record of what happened")
    return s


def _refresh_reviews(db: Session, user_id, spans: list[tuple[datetime, datetime]]) -> None:
    """A change to past time makes saved reviews of those days stale. Redo the ones that exist."""
    from app.models.review import DailyReview  # local import: reviews imports this module's neighbours
    from app.services import reviews

    tz = user_timezone(db)
    days = {d for a, b in spans for d in (a.astimezone(tz).date(), (b - timedelta(microseconds=1)).astimezone(tz).date())}
    existing = set(db.scalars(select(DailyReview.review_date).where(DailyReview.review_date.in_(days))))
    for day in sorted(existing):
        reviews.generate(db, str(user_id), day)


def _manual_out(db: Session, session_id: uuid.UUID) -> dict:
    s, t, c = db.execute(
        select(TaskSession, Task, Category)
        .join(Task, (Task.id == TaskSession.task_id) & (Task.user_id == TaskSession.user_id))
        .join(Category, Category.id == TaskSession.category_id)
        .where(TaskSession.id == session_id)
    ).one()
    return _session_out(s, t, c, 0, _now())


def create_manual(db: Session, body) -> dict:
    _check_manual_times(body.started_at, body.ended_at)
    task = _usable_task(db, body.task_id)
    s = TaskSession(
        user_id=task.user_id,
        task_id=task.id,
        category_id=task.category_id,
        started_at=body.started_at,
        ended_at=body.ended_at,
        source="manual",
        note=(body.note or "").strip() or None,
    )
    db.add(s)
    _commit(db, "That overlaps other tracked time. Pick a time that is free")
    _refresh_reviews(db, task.user_id, [(s.started_at, s.ended_at)])
    return _manual_out(db, s.id)


def update_manual(db: Session, session_id: uuid.UUID, body) -> dict:
    s = _manual_session(db, session_id)
    old = (s.started_at, s.ended_at)
    data = body.model_dump(exclude_unset=True)
    start = data.get("started_at") or s.started_at
    end = data.get("ended_at") or s.ended_at
    _check_manual_times(start, end)
    if data.get("task_id") and data["task_id"] != s.task_id:
        task = _usable_task(db, data["task_id"])
        s.task_id, s.category_id = task.id, task.category_id
    s.started_at, s.ended_at = start, end
    if "note" in data:
        s.note = (data["note"] or "").strip() or None
    _commit(db, "That overlaps other tracked time. Pick a time that is free")
    _refresh_reviews(db, s.user_id, [old, (start, end)])
    return _manual_out(db, s.id)


def delete_manual(db: Session, session_id: uuid.UUID) -> None:
    s = _manual_session(db, session_id)
    span, user_id = (s.started_at, s.ended_at), s.user_id
    db.delete(s)
    db.commit()
    _refresh_reviews(db, user_id, [span])

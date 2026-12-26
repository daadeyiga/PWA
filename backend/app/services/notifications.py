import uuid
from datetime import datetime, time, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select, text, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.time import user_timezone, user_today
from app.models.notification import Notification
from app.models.schedule import TaskSchedule
from app.models.task import OPEN_STATUSES, Task
from app.models.tracking import TaskSession
from app.services import habits as habit_service

OVERDUE_FROM_HOUR = 8  # no overdue nagging in the middle of the night
HABIT_REMINDER_FROM_HOUR = 18
LONG_TIMER_HOURS = 4
BLOCK_LOOKAHEAD = timedelta(minutes=20)  # the job runs every 15 minutes, so look a bit further than that


# ---- reading ----
def list_notifications(db: Session, unread_only: bool, limit: int) -> list[Notification]:
    q = select(Notification).order_by(Notification.created_at.desc(), Notification.id).limit(limit)
    if unread_only:
        q = q.where(Notification.read_at.is_(None))
    return list(db.scalars(q))


def unread_count(db: Session) -> int:
    return int(db.scalar(select(func.count()).select_from(Notification).where(Notification.read_at.is_(None))) or 0)


def mark_read(db: Session, notification_id: uuid.UUID) -> Notification:
    n = db.get(Notification, notification_id)
    if n is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Notification not found")
    if n.read_at is None:
        n.read_at = func.now()
        db.commit()
        db.refresh(n)
    return n


def mark_all_read(db: Session) -> int:
    changed = db.execute(update(Notification).where(Notification.read_at.is_(None)).values(read_at=func.now()).returning(Notification.id)).all()
    db.commit()
    return len(changed)


# ---- creating ----
def _enabled(db: Session, kind: str) -> bool:
    settings = db.scalar(text("select notification_settings from user_preferences limit 1")) or {}
    return bool(settings.get(kind, True))


def notify(
    db: Session,
    user_id: str,
    kind: str,
    title: str,
    dedupe_key: str,
    body: str | None = None,
    related_type: str | None = None,
    related_id: uuid.UUID | None = None,
) -> bool:
    """Creates one notification unless the user switched this kind off or this exact one exists.
    Does not commit. Returns whether a new row was written."""
    if not _enabled(db, kind):
        return False
    stmt = (
        insert(Notification)
        .values(
            user_id=uuid.UUID(str(user_id)),
            kind=kind,
            title=title,
            body=body,
            related_type=related_type,
            related_id=related_id,
            dedupe_key=dedupe_key,
        )
        .on_conflict_do_nothing(index_elements=["user_id", "dedupe_key"])
        .returning(Notification.id)  # rowcount is not reliable for this statement, a returned row is
    )
    return db.execute(stmt).first() is not None


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def generate_for_user(db: Session, user_id: str, now: datetime) -> int:
    """The reminders that depend on the clock. Safe to run every few minutes: each has a key that
    makes it appear once. The daily-review notice is written by the job right after the review."""
    tz = user_timezone(db)
    local = now.astimezone(tz)
    today = user_today(db)
    made = 0

    if local.hour >= OVERDUE_FROM_HOUR:
        overdue = int(
            db.scalar(
                select(func.count()).select_from(Task).where(
                    Task.deleted_at.is_(None), Task.status.in_(OPEN_STATUSES), Task.due_date < today
                )
            )
            or 0
        )
        if overdue:
            made += notify(
                db, user_id, "overdue_tasks", f"{_plural(overdue, 'task is', 'tasks are')} overdue",
                f"overdue:{today}", "Reschedule them or mark them done.",
            )

    if local.hour >= HABIT_REMINDER_FROM_HOUR:
        eod = db.scalar(text("select end_of_day_time from user_preferences limit 1")) or time(22, 0)
        if local.time() < eod:
            open_habits = [h for h in habit_service.list_habits(db, False) if h["today"] == "pending"]
            if open_habits:
                names = ", ".join(h["name"] for h in open_habits[:3])
                made += notify(
                    db, user_id, "habit_reminder", f"{_plural(len(open_habits), 'habit', 'habits')} still open today",
                    f"habit:{today}", names + ("..." if len(open_habits) > 3 else ""),
                )

    running = db.scalars(select(TaskSession).where(TaskSession.ended_at.is_(None))).first()
    if running is not None and now - running.started_at >= timedelta(hours=LONG_TIMER_HOURS):
        hours = int((now - running.started_at).total_seconds() // 3600)
        task = db.get(Task, running.task_id)
        made += notify(
            db, user_id, "long_timer", f"Timer has been running for {hours} h",
            f"timer:{running.id}", task.title if task else None, "task", running.task_id,
        )

    blocks = db.execute(
        select(TaskSchedule, Task)
        .join(Task, (Task.id == TaskSchedule.task_id) & (Task.user_id == TaskSchedule.user_id))
        .where(
            TaskSchedule.start_at > now,
            TaskSchedule.start_at <= now + BLOCK_LOOKAHEAD,
            Task.deleted_at.is_(None),
            Task.status.in_(OPEN_STATUSES),
        )
    ).all()
    for block, task in blocks:
        at = block.start_at.astimezone(tz).strftime("%H:%M")
        made += notify(
            db, user_id, "block_starting", f"Starting soon: {task.title}", f"block:{block.id}", f"Planned for {at}", "task", task.id
        )
    return made

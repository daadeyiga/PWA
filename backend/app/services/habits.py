import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.time import user_timezone, user_today
from app.domain import habits as maths
from app.models.category import Category
from app.models.habit import Habit, HabitLog

LOOKBACK = maths.MAX_LOOKBACK_DAYS


def _get(db: Session, habit_id: uuid.UUID) -> Habit:
    h = db.get(Habit, habit_id)
    if h is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Habit not found")
    return h


def _active_category(db: Session, category_id: uuid.UUID | None) -> None:
    if category_id is None:
        return
    c = db.get(Category, category_id)
    if c is None or c.archived_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active category")


def _logs_by_habit(db: Session, today: date) -> dict[uuid.UUID, dict[date, str]]:
    rows = db.execute(
        select(HabitLog.habit_id, HabitLog.log_date, HabitLog.status).where(
            HabitLog.log_date >= today - timedelta(days=LOOKBACK)
        )
    )
    out: dict[uuid.UUID, dict[date, str]] = {}
    for habit_id, d, s in rows:
        out.setdefault(habit_id, {})[d] = s
    return out


def _start(habit: Habit, logs: dict[date, str], tz) -> date:
    created = habit.created_at.astimezone(tz).date()
    return min([created, *logs]) if logs else created


def _out(habit: Habit, logs: dict[date, str], today: date, tz, category: Category | None) -> dict:
    start = _start(habit, logs, tz)
    days = habit.schedule_days
    return {
        "id": habit.id,
        "name": habit.name,
        "category_id": habit.category_id,
        "category_name": category.name if category else None,
        "category_color": category.color if category else None,
        "schedule_days": sorted(days),
        "archived_at": habit.archived_at,
        "streak": maths.current_streak(today, days, start, logs),
        "best_streak": maths.best_streak(today, days, start, logs),
        "rate_30": maths.completion_rate(today, 30, days, start, logs),
        "today": maths.day_state(today, today, days, start, logs),
        "week": [
            {"date": d, "state": maths.day_state(d, today, days, start, logs)}
            for d in (today - timedelta(days=i) for i in range(6, -1, -1))
        ],
    }


def list_habits(db: Session, include_archived: bool) -> list[dict]:
    today, tz = user_today(db), user_timezone(db)
    query = select(Habit, Category).outerjoin(Category, Category.id == Habit.category_id).order_by(Habit.created_at, Habit.id)
    if not include_archived:
        query = query.where(Habit.archived_at.is_(None))
    logs = _logs_by_habit(db, today)
    return [_out(h, logs.get(h.id, {}), today, tz, c) for h, c in db.execute(query)]


def _one(db: Session, habit_id: uuid.UUID) -> dict:
    today, tz = user_today(db), user_timezone(db)
    h = _get(db, habit_id)
    c = db.get(Category, h.category_id) if h.category_id else None
    return _out(h, _logs_by_habit(db, today).get(h.id, {}), today, tz, c)


def create_habit(db: Session, user_id: str, data: dict) -> dict:
    _active_category(db, data["category_id"])
    h = Habit(user_id=uuid.UUID(str(user_id)), **data)
    db.add(h)
    db.commit()
    return _one(db, h.id)


def update_habit(db: Session, habit_id: uuid.UUID, changes: dict) -> dict:
    h = _get(db, habit_id)
    for required in ("name", "schedule_days"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{required} cannot be empty")
    if changes.get("category_id") != h.category_id and "category_id" in changes:
        _active_category(db, changes["category_id"])
    for k, v in changes.items():
        setattr(h, k, v)
    db.commit()
    return _one(db, h.id)


def archive_habit(db: Session, habit_id: uuid.UUID, archive: bool) -> dict:
    h = _get(db, habit_id)
    h.archived_at = datetime.now(timezone.utc) if archive else None
    db.commit()
    return _one(db, h.id)


def set_log(db: Session, habit_id: uuid.UUID, day: date, log_status: str) -> dict:
    h = _get(db, habit_id)
    today = user_today(db)
    if h.archived_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Restore this habit before logging it")
    if day > today:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "You cannot log a day that has not happened yet")
    if day < today - timedelta(days=LOOKBACK - 1):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That day is too far back")
    stmt = insert(HabitLog).values(user_id=h.user_id, habit_id=h.id, log_date=day, status=log_status)
    db.execute(stmt.on_conflict_do_update(index_elements=["habit_id", "log_date"], set_={"status": log_status}))
    db.commit()
    return _one(db, h.id)


def delete_log(db: Session, habit_id: uuid.UUID, day: date) -> dict:
    h = _get(db, habit_id)
    log = db.scalars(select(HabitLog).where(HabitLog.habit_id == h.id, HabitLog.log_date == day)).first()
    if log is not None:
        db.delete(log)
        db.commit()
    return _one(db, h.id)


def heatmap(db: Session, weeks: int) -> list[dict]:
    today, tz = user_today(db), user_timezone(db)
    first = today - timedelta(days=weeks * 7 - 1)
    habits = db.scalars(select(Habit).where(Habit.archived_at.is_(None))).all()
    logs = _logs_by_habit(db, today)
    out = []
    for i in range(weeks * 7):
        d = first + timedelta(days=i)
        due = done = 0
        for h in habits:
            hl = logs.get(h.id, {})
            a, b = maths.day_tally(d, today, h.schedule_days, _start(h, hl, tz), hl)
            due, done = due + a, done + b
        out.append({"date": d, "due": due, "done": done})
    return out

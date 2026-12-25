"""Gathers the facts about one local day and turns them into a score."""

import uuid
from datetime import date, datetime, timezone

from sqlalchemy import and_, func, literal, or_, select, text
from sqlalchemy.orm import Session

from app.core.time import day_bounds, user_timezone, user_today
from app.domain import habits as habit_maths
from app.domain import score as maths
from app.models.category import Category
from app.models.goal import Goal
from app.models.habit import Habit
from app.models.schedule import TaskSchedule
from app.models.task import Task
from app.models.tracking import BreakSession, TaskSession
from app.services import goals as goal_service
from app.services import habits as habit_service


def _overlap_seconds(db: Session, start_col, end_col, start, end, now, *where) -> int:
    """Seconds of [start_col, end_col) that fall inside [start, end). A missing end means 'still running'."""
    stop = func.coalesce(end_col, literal(now))
    clipped = func.least(stop, literal(end)) - func.greatest(start_col, literal(start))
    q = select(func.coalesce(func.sum(func.extract("epoch", clipped)), 0)).where(start_col < end, stop > start, *where)
    return int(db.scalar(q) or 0)


def weights_for_user(db: Session) -> dict[str, float]:
    raw = db.scalar(text("select score_weights from user_preferences limit 1"))
    return maths.sanitize_weights(raw)


def daily_goal_minutes(db: Session) -> int:
    return int(db.scalar(text("select daily_work_goal_minutes from user_preferences limit 1")) or 360)


def end_of_day_reached(db: Session, day: date, now: datetime) -> bool:
    """Has the user's 'end of day' time passed for this date?"""
    tz = user_timezone(db)
    eod = db.scalar(text("select end_of_day_time from user_preferences limit 1"))
    local = now.astimezone(tz)
    if day < local.date():
        return True
    return day == local.date() and eod is not None and local.time() >= eod


def category_minutes(db: Session, start, end, now) -> list[dict]:
    stop = func.coalesce(TaskSession.ended_at, literal(now))
    clipped = func.least(stop, literal(end)) - func.greatest(TaskSession.started_at, literal(start))
    rows = db.execute(
        select(Category.name, Category.color, func.sum(func.extract("epoch", clipped)))
        .join(Category, Category.id == TaskSession.category_id)
        .where(TaskSession.started_at < end, stop > start)
        .group_by(Category.id, Category.name, Category.color)
        .order_by(func.sum(func.extract("epoch", clipped)).desc())
    ).all()
    return [{"name": n, "color": c, "minutes": round(float(s) / 60)} for n, c, s in rows]


def compute_day(db: Session, day: date, now: datetime | None = None) -> dict:
    """Everything a review stores for `day`. Reads only; the caller decides whether to save it."""
    now = now or datetime.now(timezone.utc)
    start, end = day_bounds(db, day)
    today = user_today(db)

    work_s = _overlap_seconds(db, TaskSession.started_at, TaskSession.ended_at, start, end, now)
    break_s = _overlap_seconds(db, BreakSession.started_at, BreakSession.ended_at, start, end, now)
    planned_s = _overlap_seconds(
        db, TaskSchedule.start_at, TaskSchedule.end_at, start, end, now,
        TaskSchedule.task_id.in_(select(Task.id).where(Task.deleted_at.is_(None))),
    )
    timer_running = bool(
        db.scalar(select(func.count(TaskSession.id)).where(TaskSession.ended_at.is_(None), TaskSession.started_at < end))
    )
    work_min, break_min, planned_min = round(work_s / 60), round(break_s / 60), round(planned_s / 60)

    # tasks that were due, planned or finished on the day
    scheduled = select(TaskSchedule.task_id).where(TaskSchedule.start_at < end, TaskSchedule.end_at > start)
    tasks = db.scalars(
        select(Task).where(
            Task.deleted_at.is_(None),
            Task.status != "cancelled",
            or_(Task.due_date == day, Task.id.in_(scheduled), and_(Task.completed_at >= start, Task.completed_at < end)),
        )
    ).all()
    done = [t for t in tasks if t.status == "completed" and t.completed_at is not None and t.completed_at < end]

    # habits
    logs = habit_service._logs_by_habit(db, today)
    tz = user_timezone(db)
    due = hdone = 0
    for h in db.scalars(select(Habit).where(Habit.archived_at.is_(None))):
        hl = logs.get(h.id, {})
        a, b = habit_maths.day_tally(day, today, h.schedule_days, habit_service._start(h, hl, tz), hl)
        due, hdone = due + a, hdone + b

    # goals that cover the day: achieved so far against an even pace
    pairs: list[tuple[float, float]] = []
    for g in db.scalars(select(Goal).where(Goal.archived_at.is_(None), Goal.start_date <= day, Goal.end_date >= day)):
        achieved = goal_service.measure(db, g, goal_service._linked_ids(db, g.id), until=day)
        span = (g.end_date - g.start_date).days + 1
        expected = float(g.target_value) * ((day - g.start_date).days + 1) / span
        pairs.append((achieved, expected))

    goal_min = daily_goal_minutes(db)
    values: dict[str, float | None] = {
        "task_completion": maths.task_completion(len(tasks), len(done)),
        "time_utilisation": maths.time_utilisation(work_min, goal_min),
        "planned_vs_actual": maths.planned_vs_actual(planned_min, work_min),
        "habit_completion": maths.habit_completion(due, hdone),
        "goal_progress": maths.goal_progress(pairs),
    }
    others_apply = any(v is not None for k, v in values.items() if k != "time_utilisation")
    if not others_apply and work_min == 0:
        values["time_utilisation"] = None  # a day with nothing at all has no score
    weights = weights_for_user(db)
    score, breakdown = maths.compute_score(values, weights)

    return {
        "review_date": day,
        "provisional": timer_running or not end_of_day_reached(db, day, now),
        "tasks_total": len(tasks),
        "tasks_completed": len(done),
        "work_minutes": work_min,
        "break_minutes": break_min,
        "planned_minutes": planned_min,
        "score": score,
        "score_breakdown": breakdown,
        "weights_used": weights,
        "formula_version": maths.FORMULA_VERSION,
        "_facts": {
            "daily_goal_minutes": goal_min,
            "habits_due": due,
            "habits_done": hdone,
            "timer_running": timer_running,
            "categories": category_minutes(db, start, end, now),
            "overdue_open": db.scalar(
                select(func.count(Task.id)).where(
                    Task.deleted_at.is_(None), Task.status.in_(("todo", "in_progress")), Task.due_date < day
                )
            ) or 0,
        },
    }

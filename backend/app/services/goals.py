import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, literal, or_, select
from sqlalchemy.orm import Session

from app.core.time import user_timezone, user_today
from app.models.category import Category
from app.models.goal import Goal, GoalTask
from app.models.habit import Habit, HabitLog
from app.models.task import Task
from app.models.tracking import TaskSession
from app.schemas.goal import check_goal

TASK_METRICS = ("tasks_completed", "hours_logged")


def period_of(start: date, end: date) -> str:
    days = (end - start).days + 1
    if days <= 1:
        return "daily"
    if days <= 7:
        return "weekly"
    if days <= 31:
        return "monthly"
    return "long_term"


def _get(db: Session, goal_id: uuid.UUID) -> Goal:
    g = db.get(Goal, goal_id)
    if g is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Goal not found")
    return g


def _linked_ids(db: Session, goal_id: uuid.UUID) -> list[uuid.UUID]:
    return list(db.scalars(select(GoalTask.task_id).where(GoalTask.goal_id == goal_id)))


def _bounds(db: Session, goal: Goal, until: date | None = None) -> tuple[datetime, datetime]:
    tz = user_timezone(db)
    last = min(goal.end_date, until) if until else goal.end_date
    start = datetime.combine(goal.start_date, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(last + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start, end


def measure(db: Session, goal: Goal, linked: list[uuid.UUID], until: date | None = None) -> float:
    """What the goal has reached so far (or by the end of `until`). A goal's scope is its
    category plus any linked tasks; with neither set it counts everything."""
    start, end = _bounds(db, goal, until)
    last_day = min(goal.end_date, until) if until else goal.end_date

    if goal.metric_type == "tasks_completed":
        q = select(func.count(Task.id)).where(
            Task.deleted_at.is_(None), Task.status == "completed", Task.completed_at >= start, Task.completed_at < end
        )
        scope = [c for c in (Task.category_id == goal.category_id if goal.category_id else None,
                             Task.id.in_(linked) if linked else None) if c is not None]
        if scope:
            q = q.where(or_(*scope))
        return float(db.scalar(q) or 0)

    if goal.metric_type == "hours_logged":
        now = datetime.now(timezone.utc)
        clipped_start = func.greatest(TaskSession.started_at, literal(start))
        clipped_end = func.least(func.coalesce(TaskSession.ended_at, literal(now)), literal(end))
        q = select(func.coalesce(func.sum(func.extract("epoch", clipped_end - clipped_start)), 0)).where(
            TaskSession.started_at < end, func.coalesce(TaskSession.ended_at, literal(now)) > start
        )
        # the session keeps the category the work was done under
        scope = [c for c in (TaskSession.category_id == goal.category_id if goal.category_id else None,
                             TaskSession.task_id.in_(linked) if linked else None) if c is not None]
        if scope:
            q = q.where(or_(*scope))
        return round(float(db.scalar(q) or 0) / 3600, 2)

    q = (
        select(func.count(HabitLog.id))
        .join(Habit, Habit.id == HabitLog.habit_id)
        .where(HabitLog.status == "done", HabitLog.log_date >= goal.start_date, HabitLog.log_date <= last_day)
    )
    if goal.habit_id:
        q = q.where(HabitLog.habit_id == goal.habit_id)
    elif goal.category_id:
        q = q.where(Habit.category_id == goal.category_id)
    return float(db.scalar(q) or 0)


def _out(db: Session, goal: Goal, today: date, linked: list[uuid.UUID]) -> dict:
    current = measure(db, goal, linked)
    target = float(goal.target_value)
    done = current >= target
    if done:
        state = "completed"
    elif goal.end_date < today:
        state = "overdue"
    else:
        state = "in_progress"
    days_left = 0 if goal.end_date < today else (goal.end_date - max(today, goal.start_date)).days + 1
    remaining = max(0.0, round(target - current, 2))
    category = db.get(Category, goal.category_id) if goal.category_id else None
    habit = db.get(Habit, goal.habit_id) if goal.habit_id else None
    return {
        "id": goal.id,
        "title": goal.title,
        "metric_type": goal.metric_type,
        "target_value": target,
        "start_date": goal.start_date,
        "end_date": goal.end_date,
        "category_id": goal.category_id,
        "category_name": category.name if category else None,
        "habit_id": goal.habit_id,
        "habit_name": habit.name if habit else None,
        "archived_at": goal.archived_at,
        "period": period_of(goal.start_date, goal.end_date),
        "status": state,
        "current_value": current,
        "percent": int(current / target * 100),
        "remaining": remaining,
        "days_left": days_left,
        "per_day_needed": round(remaining / days_left, 2) if state == "in_progress" and days_left > 0 else None,
    }


def _validate_refs(db: Session, goal: Goal) -> None:
    if goal.category_id:
        c = db.get(Category, goal.category_id)
        if c is None or c.archived_at is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active category")
    if goal.habit_id:
        h = db.get(Habit, goal.habit_id)
        if h is None or h.archived_at is not None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Choose an active habit")


def list_goals(db: Session, state: str | None, period: str | None, include_archived: bool) -> list[dict]:
    today = user_today(db)
    q = select(Goal).order_by(Goal.end_date, Goal.created_at, Goal.id)
    if not include_archived:
        q = q.where(Goal.archived_at.is_(None))
    out = []
    for g in db.scalars(q):
        item = _out(db, g, today, _linked_ids(db, g.id))
        if (state is None or item["status"] == state) and (period is None or item["period"] == period):
            out.append(item)
    return out


def get_goal(db: Session, goal_id: uuid.UUID) -> dict:
    g = _get(db, goal_id)
    linked = _linked_ids(db, goal_id)
    out = _out(db, g, user_today(db), linked)
    rows = db.execute(
        select(Task, Category)
        .join(Category, Category.id == Task.category_id)
        .where(Task.id.in_(linked), Task.deleted_at.is_(None))
        .order_by(Task.title)
    ).all() if linked else []
    out["linked_tasks"] = [
        {"id": t.id, "title": t.title, "status": t.status, "category_color": c.color} for t, c in rows
    ]
    return out


def create_goal(db: Session, user_id: str, data: dict) -> dict:
    g = Goal(user_id=uuid.UUID(str(user_id)), **data)
    _validate_refs(db, g)
    db.add(g)
    db.commit()
    return get_goal(db, g.id)


def update_goal(db: Session, goal_id: uuid.UUID, changes: dict) -> dict:
    g = _get(db, goal_id)
    for required in ("title", "target_value", "start_date", "end_date"):
        if required in changes and changes[required] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{required} cannot be empty")
    for k, v in changes.items():
        setattr(g, k, v)
    try:
        check_goal(g.metric_type, Decimal(g.target_value), g.start_date, g.end_date, g.category_id, g.habit_id)
    except ValueError as e:
        db.rollback()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    if "category_id" in changes or "habit_id" in changes:
        _validate_refs(db, g)
    db.commit()
    return get_goal(db, g.id)


def archive_goal(db: Session, goal_id: uuid.UUID, archive: bool) -> dict:
    g = _get(db, goal_id)
    g.archived_at = datetime.now(timezone.utc) if archive else None
    db.commit()
    return get_goal(db, g.id)


def link_task(db: Session, goal_id: uuid.UUID, task_id: uuid.UUID) -> dict:
    g = _get(db, goal_id)
    if g.metric_type not in TASK_METRICS:
        raise HTTPException(status.HTTP_409_CONFLICT, "Tasks can only be linked to task and hours goals")
    t = db.get(Task, task_id)
    if t is None or t.deleted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Task not found")
    if db.get(GoalTask, (goal_id, task_id)) is None:
        db.add(GoalTask(goal_id=goal_id, task_id=task_id, user_id=g.user_id))
        db.commit()
    return get_goal(db, goal_id)


def unlink_task(db: Session, goal_id: uuid.UUID, task_id: uuid.UUID) -> dict:
    _get(db, goal_id)
    link = db.get(GoalTask, (goal_id, task_id))
    if link is not None:
        db.delete(link)
        db.commit()
    return get_goal(db, goal_id)

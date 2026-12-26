from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.time import day_bounds, user_timezone
from app.domain.days import split_by_local_day
from app.models.category import Category
from app.models.review import DailyReview
from app.models.schedule import TaskSchedule
from app.models.task import Task
from app.models.tracking import TaskSession

MAX_RANGE_DAYS = 366


def summary(db: Session, day_from: date, day_to: date) -> dict:
    if day_to < day_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' must not be before 'from'")
    if (day_to - day_from).days > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ask for at most a year at a time")
    tz = user_timezone(db)
    start, _ = day_bounds(db, day_from)
    _, end = day_bounds(db, day_to)
    now = datetime.now(timezone.utc)

    def clip(a: datetime, b: datetime):
        return max(a, start), min(b, end)

    work: dict[date, float] = defaultdict(float)
    by_cat: dict[tuple[str, str], float] = defaultdict(float)
    sessions = db.execute(
        select(TaskSession, Category)
        .join(Category, Category.id == TaskSession.category_id)
        .where(TaskSession.started_at < end, (TaskSession.ended_at.is_(None)) | (TaskSession.ended_at > start))
    ).all()
    for s, c in sessions:
        a, b = clip(s.started_at, s.ended_at or now)
        for d, secs in split_by_local_day(a, b, tz).items():
            work[d] += secs
            by_cat[(c.name, c.color)] += secs

    planned: dict[date, float] = defaultdict(float)
    blocks = db.execute(
        select(TaskSchedule)
        .join(Task, Task.id == TaskSchedule.task_id)
        .where(Task.deleted_at.is_(None), TaskSchedule.start_at < end, TaskSchedule.end_at > start)
    ).scalars()
    for blk in blocks:
        a, b = clip(blk.start_at, blk.end_at)
        for d, secs in split_by_local_day(a, b, tz).items():
            planned[d] += secs

    completed: dict[date, int] = defaultdict(int)
    for (at,) in db.execute(
        select(Task.completed_at).where(Task.deleted_at.is_(None), Task.completed_at >= start, Task.completed_at < end)
    ):
        completed[at.astimezone(tz).date()] += 1

    reviews = {
        r.review_date: r
        for r in db.scalars(
            select(DailyReview).where(DailyReview.review_date >= day_from, DailyReview.review_date <= day_to)
        )
    }
    scores = {d: float(r.score) for d, r in reviews.items() if r.score is not None}

    days = []
    d = day_from
    while d <= day_to:
        days.append(
            {
                "date": d,
                "work_minutes": round(work.get(d, 0) / 60),
                "planned_minutes": round(planned.get(d, 0) / 60),
                "tasks_completed": completed.get(d, 0),
                "score": scores.get(d),
                # how many tasks the day had, known once its review is saved
                "tasks_total": reviews[d].tasks_total if d in reviews else None,
            }
        )
        d += timedelta(days=1)

    active = [x for x in days if x["work_minutes"] > 0]
    scored = [x for x in days if x["score"] is not None]
    total_work = sum(x["work_minutes"] for x in days)
    return {
        "days": days,
        "categories": [
            {"name": n, "color": c, "minutes": round(s / 60)}
            for (n, c), s in sorted(by_cat.items(), key=lambda kv: -kv[1])
            if round(s / 60) > 0
        ],
        "totals": {
            "work_minutes": total_work,
            "planned_minutes": sum(x["planned_minutes"] for x in days),
            "tasks_completed": sum(x["tasks_completed"] for x in days),
            "active_days": len(active),
            "avg_work_minutes_per_active_day": round(total_work / len(active)) if active else 0,
            "avg_score": round(sum(x["score"] for x in scored) / len(scored), 1) if scored else None,
            "best_day": max(scored, key=lambda x: (x["score"], x["date"])) if scored else None,
        },
    }

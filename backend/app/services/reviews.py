import uuid
from datetime import date, datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.time import user_today
from app.db.session import make_session
from app.models.review import DailyReview
from app.services import notifications, scoring

MAX_RANGE_DAYS = 366


def _hm(minutes: int) -> str:
    h, m = divmod(int(minutes), 60)
    if h == 0:
        return f"{m} min"
    return f"{h} h" if m == 0 else f"{h} h {m} min"


def observations(r: dict) -> list[str]:
    """Plain sentences about the day, worked out from the numbers (no guessing)."""
    f = r["_facts"]
    out: list[str] = []
    if r["tasks_total"]:
        out.append(f"You finished {r['tasks_completed']} of {r['tasks_total']} tasks that were due, planned or done today.")
    else:
        out.append("No tasks were due, planned or finished today.")
    if r["work_minutes"]:
        pct = round(r["work_minutes"] / f["daily_goal_minutes"] * 100)
        out.append(f"You worked {_hm(r['work_minutes'])}, {pct}% of your {_hm(f['daily_goal_minutes'])} goal.")
    else:
        out.append("No work time was tracked.")
    if r["planned_minutes"]:
        out.append(f"You planned {_hm(r['planned_minutes'])} in the calendar and worked {_hm(r['work_minutes'])}.")
    if f["categories"]:
        top = f["categories"][0]
        out.append(f"Most time went to {top['name']} ({_hm(top['minutes'])}).")
    if r["break_minutes"]:
        out.append(f"You took {_hm(r['break_minutes'])} of breaks.")
    if f["habits_due"]:
        out.append(f"Habits: {f['habits_done']} of {f['habits_due']} done.")
    if f["overdue_open"]:
        n = f["overdue_open"]
        out.append(f"{n} open {'task is' if n == 1 else 'tasks are'} past {'its' if n == 1 else 'their'} due date.")
    if f["timer_running"]:
        out.append("A timer was still running, so this score can change.")
    elif r["provisional"]:
        out.append("The day is not over yet, so this score can change.")
    return out


def _fields(computed: dict) -> dict:
    d = {k: v for k, v in computed.items() if not k.startswith("_")}
    d["observations"] = observations(computed)
    return d


def _check_day(db: Session, day: date) -> None:
    if day > user_today(db):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That day has not happened yet")


def _out(review: DailyReview) -> dict:
    return {
        "review_date": review.review_date,
        "provisional": review.provisional,
        "tasks_total": review.tasks_total,
        "tasks_completed": review.tasks_completed,
        "work_minutes": review.work_minutes,
        "break_minutes": review.break_minutes,
        "planned_minutes": review.planned_minutes,
        "score": float(review.score) if review.score is not None else None,
        "score_breakdown": review.score_breakdown,
        "weights_used": review.weights_used,
        "formula_version": review.formula_version,
        "observations": review.observations,
        "reflection": review.reflection,
        "generated_at": review.generated_at,
        "updated_at": review.updated_at,
    }


def live(db: Session, day: date) -> dict:
    """The review as it would be if generated now. Nothing is saved."""
    _check_day(db, day)
    now = datetime.now(timezone.utc)
    f = _fields(scoring.compute_day(db, day, now))
    return {**f, "reflection": None, "generated_at": now, "updated_at": now}


def get_review(db: Session, day: date) -> dict:
    r = db.scalars(select(DailyReview).where(DailyReview.review_date == day)).first()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No review for this day yet")
    return _out(r)


def generate(db: Session, user_id: str, day: date) -> dict:
    """Works out the day and saves it. Regenerating keeps the user's own reflection."""
    _check_day(db, day)
    now = datetime.now(timezone.utc)
    fields = _fields(scoring.compute_day(db, day, now))
    stmt = insert(DailyReview).values(user_id=uuid.UUID(str(user_id)), generated_at=now, updated_at=now, **fields)
    update = {k: v for k, v in fields.items() if k != "review_date"}
    db.execute(
        stmt.on_conflict_do_update(index_elements=["user_id", "review_date"], set_={**update, "generated_at": now, "updated_at": now})
    )
    db.commit()
    return get_review(db, day)


def list_reviews(db: Session, day_from: date, day_to: date) -> list[dict]:
    if day_to < day_from:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "'to' must not be before 'from'")
    if (day_to - day_from).days > MAX_RANGE_DAYS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ask for at most a year at a time")
    rows = db.scalars(
        select(DailyReview).where(DailyReview.review_date >= day_from, DailyReview.review_date <= day_to).order_by(DailyReview.review_date.desc())
    )
    return [_out(r) for r in rows]


def set_reflection(db: Session, day: date, reflection: str | None) -> dict:
    r = db.scalars(select(DailyReview).where(DailyReview.review_date == day)).first()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Generate the review first")
    r.reflection = (reflection or "").strip() or None
    r.updated_at = datetime.now(timezone.utc)
    db.commit()
    return _out(r)


def run_daily_job(engine: Engine, now: datetime | None = None) -> dict:
    """For every user: write the review for yesterday, and for today once their end-of-day
    time has passed, unless a final one already exists. Safe to run as often as you like.
    Each user is handled in their own session, so the database rules (RLS) still apply."""
    now = now or datetime.now(timezone.utc)
    with engine.connect() as conn:
        users = [str(r[0]) for r in conn.execute(text("select user_id from user_preferences"))]
    summary = {"users": len(users), "generated": 0, "failed": 0, "notifications": 0}
    for uid in users:
        db = make_session(engine, uid)
        try:
            today = user_today(db)
            for day in (today - timedelta(days=1), today):
                if day == today and not scoring.end_of_day_reached(db, day, now):
                    continue
                existing = db.scalars(select(DailyReview).where(DailyReview.review_date == day)).first()
                if existing is not None and not existing.provisional:
                    continue
                review = generate(db, uid, day)
                summary["generated"] += 1
                if not review["provisional"]:
                    score = f"Score {round(review['score'])}" if review["score"] is not None else "No score, nothing was planned or tracked"
                    notifications.notify(
                        db, uid, "review_ready", f"Your review for {day.strftime('%d %b')} is ready", f"review:{day}", score
                    )
                    db.commit()
            summary["notifications"] += notifications.generate_for_user(db, uid, now)
            db.commit()
        except Exception:  # one user's problem must not stop everybody else's review
            db.rollback()
            summary["failed"] += 1
        finally:
            db.close()
    return summary

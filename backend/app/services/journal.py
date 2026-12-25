import uuid
from datetime import date

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.time import user_today
from app.models.settings import JournalEntry
from app.schemas.settings import JournalIn


def _clean(text: str | None) -> str | None:
    text = (text or "").strip()
    return text or None


def list_entries(db: Session, day_from: date | None, day_to: date | None, q: str | None, limit: int) -> list[JournalEntry]:
    stmt = select(JournalEntry).order_by(JournalEntry.entry_date.desc()).limit(limit)
    if day_from:
        stmt = stmt.where(JournalEntry.entry_date >= day_from)
    if day_to:
        stmt = stmt.where(JournalEntry.entry_date <= day_to)
    if q and q.strip():
        like = "%" + q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(
            or_(*(c.ilike(like, escape="\\") for c in (JournalEntry.achievements, JournalEntry.challenges, JournalEntry.notes)))
        )
    return list(db.scalars(stmt))


def get_entry(db: Session, day: date) -> JournalEntry:
    entry = db.scalar(select(JournalEntry).where(JournalEntry.entry_date == day))
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No entry for that day")
    return entry


def save_entry(db: Session, user_id: str, day: date, body: JournalIn) -> JournalEntry:
    if day > user_today(db):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "That day has not happened yet")
    values = {
        "mood": body.mood,
        "achievements": _clean(body.achievements),
        "challenges": _clean(body.challenges),
        "notes": _clean(body.notes),
    }
    if all(v is None for v in values.values()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Write something or pick a mood first")
    stmt = insert(JournalEntry).values(user_id=uuid.UUID(str(user_id)), entry_date=day, **values)
    db.execute(stmt.on_conflict_do_update(index_elements=["user_id", "entry_date"], set_=values))
    db.commit()
    return get_entry(db, day)


def delete_entry(db: Session, day: date) -> None:
    db.delete(get_entry(db, day))
    db.commit()

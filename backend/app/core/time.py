from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings


def user_timezone(db: Session) -> ZoneInfo:
    name = db.scalar(text("select timezone from user_preferences limit 1")) or get_settings().timezone
    try:
        return ZoneInfo(name)
    except ZoneInfoNotFoundError:
        return ZoneInfo(get_settings().timezone)


def user_today(db: Session) -> date:
    """Today's date where the user lives. Days are decided by their timezone, not the server's."""
    return datetime.now(user_timezone(db)).date()

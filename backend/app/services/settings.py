import uuid
from datetime import time

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.settings import Profile, UserPreferences
from app.schemas.settings import NOTIFICATION_KINDS, SettingsPatch


def _rows(db: Session, user_id: str) -> tuple[Profile, UserPreferences]:
    uid = uuid.UUID(str(user_id))
    profile = db.get(Profile, uid)
    prefs = db.get(UserPreferences, uid)
    if profile is None or prefs is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account is not set up yet. Sign out and in again")
    return profile, prefs


def _out(profile: Profile, prefs: UserPreferences) -> dict:
    return {
        "display_name": profile.display_name,
        "timezone": prefs.timezone,
        "week_starts_on": prefs.week_starts_on,
        "end_of_day_time": prefs.end_of_day_time,
        "daily_work_goal_minutes": prefs.daily_work_goal_minutes,
        "theme": prefs.theme,
        "score_weights": prefs.score_weights,
        "notification_settings": {k: bool((prefs.notification_settings or {}).get(k, True)) for k in NOTIFICATION_KINDS},
    }


def get(db: Session, user_id: str) -> dict:
    return _out(*_rows(db, user_id))


def update(db: Session, user_id: str, patch: SettingsPatch) -> dict:
    profile, prefs = _rows(db, user_id)
    data = patch.model_dump(exclude_unset=True)
    if "display_name" in data:
        name = (data.pop("display_name") or "").strip()
        profile.display_name = name or None
    if "notification_settings" in data:
        merged = dict(prefs.notification_settings or {})
        merged.update(data.pop("notification_settings"))
        prefs.notification_settings = merged
    for key, value in data.items():
        if value is None:
            continue  # null means "leave as it is" for the required settings
        setattr(prefs, key, value)
    db.commit()
    db.refresh(profile)
    db.refresh(prefs)
    return _out(profile, prefs)


def reset_preferences(db: Session, user_id: str) -> dict:
    """Back to the defaults from the schema. Name and notification switches stay."""
    profile, prefs = _rows(db, user_id)
    prefs.timezone = "Europe/Amsterdam"
    prefs.week_starts_on = 1
    prefs.end_of_day_time = time(22, 0)
    prefs.daily_work_goal_minutes = 360
    prefs.theme = "light"
    prefs.score_weights = {
        "task_completion": 30,
        "time_utilisation": 20,
        "planned_vs_actual": 20,
        "habit_completion": 15,
        "goal_progress": 15,
    }
    db.commit()
    db.refresh(prefs)
    return _out(profile, prefs)


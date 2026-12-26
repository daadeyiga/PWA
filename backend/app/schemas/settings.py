from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, field_validator

SCORE_PARTS = ("task_completion", "time_utilisation", "planned_vs_actual", "habit_completion", "goal_progress")
NOTIFICATION_KINDS = ("review_ready", "overdue_tasks", "habit_reminder", "long_timer", "block_starting")


class SettingsOut(BaseModel):
    display_name: str | None
    timezone: str
    week_starts_on: int
    end_of_day_time: time
    daily_work_goal_minutes: int
    theme: str
    score_weights: dict[str, float]
    notification_settings: dict[str, bool]  # every kind is listed; missing means on


class SettingsPatch(BaseModel):
    display_name: str | None = Field(default=None, max_length=80)
    timezone: str | None = None
    week_starts_on: int | None = Field(default=None, ge=0, le=1)
    end_of_day_time: time | None = None
    daily_work_goal_minutes: int | None = Field(default=None, ge=15, le=1440)
    theme: str | None = Field(default=None, pattern="^(light|dark)$")
    score_weights: dict[str, float] | None = None
    notification_settings: dict[str, bool] | None = None

    @field_validator("timezone")
    @classmethod
    def _zone(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            ZoneInfo(v)
        except Exception as e:  # unknown key, bad characters, empty
            raise ValueError("Unknown time zone. Use a name like Europe/Amsterdam") from e
        return v

    @field_validator("score_weights")
    @classmethod
    def _weights(cls, v: dict[str, float] | None) -> dict[str, float] | None:
        if v is None:
            return v
        if set(v) != set(SCORE_PARTS):
            raise ValueError("Give a weight for all five parts")
        if any(w < 0 or w > 100 for w in v.values()):
            raise ValueError("Each weight must be between 0 and 100")
        if abs(sum(v.values()) - 100) > 0.001:
            raise ValueError("The weights must add up to 100")
        return v

    @field_validator("notification_settings")
    @classmethod
    def _kinds(cls, v: dict[str, bool] | None) -> dict[str, bool] | None:
        if v is not None and not set(v) <= set(NOTIFICATION_KINDS):
            raise ValueError("Unknown notification kind")
        return v


class JournalIn(BaseModel):
    mood: int | None = Field(default=None, ge=1, le=5)
    achievements: str | None = Field(default=None, max_length=5000)
    challenges: str | None = Field(default=None, max_length=5000)
    notes: str | None = Field(default=None, max_length=5000)


class JournalOut(BaseModel):
    entry_date: date
    mood: int | None
    achievements: str | None
    challenges: str | None
    notes: str | None
    created_at: datetime
    updated_at: datetime

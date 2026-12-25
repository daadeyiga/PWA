"""Habit maths. Pure functions: no database, no clock, so they are easy to test.

Rules in plain words:
- A habit is *due* on the weekdays in its schedule (1 = Monday ... 7 = Sunday), from the day it started.
- A due day with no log is *missed*, except today, which is still *pending*.
- A *skipped* day is excused: it neither counts nor breaks anything.
- A day that is not scheduled is neutral, even if the habit was ticked that day.
"""

from datetime import date, timedelta
from typing import Literal, Mapping, Sequence

DayState = Literal["done", "skipped", "missed", "pending", "not_scheduled", "before_start", "future"]

MAX_LOOKBACK_DAYS = 366


def is_scheduled(d: date, schedule_days: Sequence[int]) -> bool:
    return d.isoweekday() in schedule_days


def day_state(d: date, today: date, schedule_days: Sequence[int], start: date, logs: Mapping[date, str]) -> DayState:
    if d > today:
        return "future"
    if d < start:
        return "before_start"
    log = logs.get(d)
    if log == "done":
        return "done"
    if log == "skipped":
        return "skipped"
    if not is_scheduled(d, schedule_days):
        return "not_scheduled"
    return "pending" if d == today else "missed"


def counts_as_done(state: DayState, d: date, schedule_days: Sequence[int]) -> bool:
    return state == "done" and is_scheduled(d, schedule_days)


def current_streak(today: date, schedule_days: Sequence[int], start: date, logs: Mapping[date, str]) -> int:
    """Due days done in a row, counting back from today. Today being still open does not break it."""
    streak = 0
    d = today
    for _ in range(MAX_LOOKBACK_DAYS):
        if d < start:
            break
        state = day_state(d, today, schedule_days, start, logs)
        if counts_as_done(state, d, schedule_days):
            streak += 1
        elif state == "missed":
            break
        d -= timedelta(days=1)
    return streak


def best_streak(today: date, schedule_days: Sequence[int], start: date, logs: Mapping[date, str]) -> int:
    best = run = 0
    d = max(start, today - timedelta(days=MAX_LOOKBACK_DAYS - 1))
    while d <= today:
        state = day_state(d, today, schedule_days, start, logs)
        if counts_as_done(state, d, schedule_days):
            run += 1
            best = max(best, run)
        elif state == "missed":
            run = 0
        d += timedelta(days=1)
    return best


def completion_rate(
    today: date, days: int, schedule_days: Sequence[int], start: date, logs: Mapping[date, str]
) -> float | None:
    """Done / (done + missed) over the last `days` days. None if nothing was due."""
    done = missed = 0
    for i in range(days):
        d = today - timedelta(days=i)
        state = day_state(d, today, schedule_days, start, logs)
        if counts_as_done(state, d, schedule_days):
            done += 1
        elif state == "missed":
            missed += 1
    total = done + missed
    return None if total == 0 else done / total


def day_tally(d: date, today: date, schedule_days: Sequence[int], start: date, logs: Mapping[date, str]) -> tuple[int, int]:
    """(due, done) for one habit on one day, for the heatmap. Skipped and unscheduled days are not due."""
    state = day_state(d, today, schedule_days, start, logs)
    if state in ("missed", "pending"):
        return 1, 0
    if counts_as_done(state, d, schedule_days):
        return 1, 1
    return 0, 0

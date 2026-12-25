from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo


def split_by_local_day(start: datetime, end: datetime, tz: ZoneInfo) -> dict[date, float]:
    """Seconds of [start, end) that fall on each local calendar day. Handles midnight and DST."""
    out: dict[date, float] = {}
    if end <= start:
        return out
    day = start.astimezone(tz).date()
    while True:
        day_start = datetime.combine(day, time.min, tzinfo=tz)
        day_end = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
        lo, hi = max(start, day_start), min(end, day_end)
        if hi > lo:
            out[day] = out.get(day, 0.0) + (hi - lo).total_seconds()
        if day_end >= end:
            return out
        day += timedelta(days=1)

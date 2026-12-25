from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.domain.days import split_by_local_day

AMS = ZoneInfo("Europe/Amsterdam")


def utc(*a):
    return datetime(*a, tzinfo=timezone.utc)


def test_inside_one_day():
    assert split_by_local_day(utc(2026, 12, 24, 9), utc(2026, 12, 24, 10), AMS) == {date(2026, 12, 24): 3600}


def test_crossing_local_midnight():
    # 23:00 to 01:00 Amsterdam (winter, UTC+1) = 22:00 to 00:00 UTC
    out = split_by_local_day(utc(2026, 12, 24, 22), utc(2026, 12, 25, 0), AMS)
    assert out == {date(2026, 12, 24): 3600, date(2026, 12, 25): 3600}


def test_utc_evening_is_already_tomorrow_locally():
    # 23:30 UTC on the 24th is 00:30 on the 25th in Amsterdam
    assert split_by_local_day(utc(2026, 12, 24, 23, 30), utc(2026, 12, 24, 23, 45), AMS) == {date(2026, 12, 25): 900}


def test_spanning_several_days():
    out = split_by_local_day(utc(2026, 12, 23, 12), utc(2026, 12, 26, 12), AMS)
    assert sum(out.values()) == 3 * 86400
    assert out[date(2026, 12, 24)] == 86400 and out[date(2026, 12, 25)] == 86400


def test_dst_day_is_23_hours_long():
    # 2026-03-29 clocks go forward in Amsterdam. Cover the whole local day.
    out = split_by_local_day(utc(2026, 3, 28, 23), utc(2026, 3, 29, 22), AMS)
    assert out == {date(2026, 3, 29): 23 * 3600}


def test_empty_or_backwards():
    assert split_by_local_day(utc(2026, 1, 1, 5), utc(2026, 1, 1, 5), AMS) == {}
    assert split_by_local_day(utc(2026, 1, 1, 6), utc(2026, 1, 1, 5), AMS) == {}

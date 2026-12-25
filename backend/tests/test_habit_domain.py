from datetime import date, timedelta

from app.domain.habits import best_streak, completion_rate, current_streak, day_state, day_tally

EVERY = [1, 2, 3, 4, 5, 6, 7]
WEEKDAYS = [1, 2, 3, 4, 5]
TODAY = date(2026, 12, 25)  # a Friday
START = date(2026, 11, 1)


def days_back(*offsets_and_status):
    """logs from pairs like (1, 'done') = yesterday done"""
    return {TODAY - timedelta(days=o): s for o, s in offsets_and_status}


def test_day_states():
    logs = {TODAY: "done", TODAY - timedelta(days=1): "skipped"}
    assert day_state(TODAY + timedelta(days=1), TODAY, EVERY, START, logs) == "future"
    assert day_state(START - timedelta(days=1), TODAY, EVERY, START, logs) == "before_start"
    assert day_state(TODAY, TODAY, EVERY, START, logs) == "done"
    assert day_state(TODAY - timedelta(days=1), TODAY, EVERY, START, logs) == "skipped"
    assert day_state(TODAY - timedelta(days=2), TODAY, EVERY, START, logs) == "missed"
    assert day_state(TODAY, TODAY, EVERY, START, {}) == "pending"
    assert day_state(date(2026, 12, 26), date(2026, 12, 27), WEEKDAYS, START, {}) == "not_scheduled"  # a Saturday


def test_streak_counts_back_and_ignores_open_today():
    logs = days_back((1, "done"), (2, "done"), (3, "done"))
    assert current_streak(TODAY, EVERY, START, logs) == 3  # today is still open
    logs[TODAY] = "done"
    assert current_streak(TODAY, EVERY, START, logs) == 4


def test_streak_breaks_on_a_missed_day():
    logs = days_back((1, "done"), (3, "done"), (4, "done"))  # day 2 missed
    assert current_streak(TODAY, EVERY, START, logs) == 1


def test_skipped_and_unscheduled_days_do_not_break_the_streak():
    # Mon-Fri habit. Friday today. Thu done, Wed skipped, Tue done: streak 2, weekend not involved.
    logs = days_back((1, "done"), (2, "skipped"), (3, "done"))
    assert current_streak(TODAY, WEEKDAYS, START, logs) == 2
    # Friday done, weekend nothing, Monday: crossing a weekend keeps it alive
    monday = date(2026, 12, 28)
    logs = {date(2026, 12, 24): "done", date(2026, 12, 25): "done", monday: "done"}
    assert current_streak(monday, WEEKDAYS, START, logs) == 3


def test_ticking_an_unscheduled_day_is_neutral():
    saturday = date(2026, 12, 26)
    logs = {date(2026, 12, 25): "done", saturday: "done"}
    assert current_streak(saturday, WEEKDAYS, START, logs) == 1


def test_streak_stops_at_the_start_date():
    start = TODAY - timedelta(days=2)
    logs = days_back((0, "done"), (1, "done"), (2, "done"))
    assert current_streak(TODAY, EVERY, start, logs) == 3


def test_best_streak():
    logs = days_back((1, "done"), (2, "done"), (3, "done"), (5, "done"), (6, "done"))  # 4 missed
    assert best_streak(TODAY, EVERY, START, logs) == 3
    assert current_streak(TODAY, EVERY, START, logs) == 3


def test_rate():
    # 10 days, 7 done, 3 missed
    logs = {TODAY - timedelta(days=i): "done" for i in (1, 2, 3, 4, 5, 6, 8)}
    rate = completion_rate(TODAY, 10, EVERY, TODAY - timedelta(days=9), logs)
    # today is pending (not counted), so 9 days count: 7 done and 2 missed
    assert round(rate, 4) == round(7 / 9, 4)


def test_rate_ignores_skipped_and_unscheduled_and_empty():
    assert completion_rate(TODAY, 30, EVERY, TODAY, {}) is None  # only today, still pending
    logs = {TODAY - timedelta(days=1): "skipped"}
    assert completion_rate(TODAY, 30, EVERY, TODAY - timedelta(days=1), logs) is None
    # extra ticks on unscheduled days do not push the rate above 100%
    saturday, friday = date(2026, 12, 26), date(2026, 12, 25)
    logs = {friday: "done", saturday: "done"}
    assert completion_rate(saturday, 2, WEEKDAYS, friday, logs) == 1.0


def test_day_tally_for_the_heatmap():
    logs = days_back((1, "done"), (2, "skipped"))
    assert day_tally(TODAY - timedelta(days=1), TODAY, EVERY, START, logs) == (1, 1)
    assert day_tally(TODAY - timedelta(days=2), TODAY, EVERY, START, logs) == (0, 0)  # excused
    assert day_tally(TODAY - timedelta(days=3), TODAY, EVERY, START, logs) == (1, 0)  # missed
    assert day_tally(TODAY, TODAY, EVERY, START, logs) == (1, 0)  # pending
    assert day_tally(TODAY + timedelta(days=1), TODAY, EVERY, START, logs) == (0, 0)

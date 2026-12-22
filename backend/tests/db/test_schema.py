"""Schema rule tests. They need a Postgres to run against.

Set TEST_DATABASE_ADMIN_URL to a superuser connection, for example
postgresql://postgres@localhost:5432/postgres (docker compose up -d first).
A throwaway database is created and dropped by the tests. Skipped if unset.
"""
import os
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg import errors
from psycopg.conninfo import make_conninfo

ADMIN_URL = os.environ.get("TEST_DATABASE_ADMIN_URL")
HERE = Path(__file__).parent
SCHEMA = HERE.parent.parent / "alembic" / "sql" / "0001_initial_schema.sql"

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")


@pytest.fixture
def db(dburl):
    conn = psycopg.connect(dburl)
    yield conn
    conn.rollback()
    conn.close()


def make_user(db, email=None):
    uid = db.execute(
        "insert into auth.users (email) values (%s) returning id",
        (email or f"{uuid.uuid4().hex}@example.com",),
    ).fetchone()[0]
    return uid


def make_task(db, uid):
    cat = db.execute(
        "insert into categories (user_id, name) values (%s, %s) returning id",
        (uid, "Education"),
    ).fetchone()[0]
    task = db.execute(
        "insert into tasks (user_id, category_id, title) values (%s, %s, 'Assignment') returning id",
        (uid, cat),
    ).fetchone()[0]
    return cat, task


def start_session(db, uid, cat, task, start, end=None):
    db.execute(
        "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
        "values (%s, %s, %s, %s::timestamptz, %s::timestamptz)",
        (uid, task, cat, start, end),
    )


def make_session(db, uid, cat, task, start, end):
    return db.execute(
        "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
        "values (%s, %s, %s, %s::timestamptz, %s::timestamptz) returning id",
        (uid, task, cat, start, end),
    ).fetchone()[0]


def make_break(db, uid, task, session, start, end=None):
    return db.execute(
        "insert into break_sessions (user_id, task_id, task_session_id, started_at, ended_at) "
        "values (%s, %s, %s, %s::timestamptz, %s::timestamptz) returning id",
        (uid, task, session, start, end),
    ).fetchone()[0]


def test_new_auth_user_gets_profile_and_preferences(db):
    uid = make_user(db)
    assert db.execute("select count(*) from profiles where id=%s", (uid,)).fetchone()[0] == 1
    tz = db.execute("select timezone from user_preferences where user_id=%s", (uid,)).fetchone()[0]
    assert tz == "Europe/Amsterdam"


def test_only_one_running_session_per_user(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    start_session(db, uid, cat, task, "2026-12-21 10:00+01")
    # blocked by the one-open-session index or the overlap rule, whichever fires first
    with pytest.raises((errors.UniqueViolation, errors.ExclusionViolation)):
        start_session(db, uid, cat, task, "2026-12-21 11:00+01")


def test_sessions_cannot_overlap(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    start_session(db, uid, cat, task, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    with pytest.raises(errors.ExclusionViolation):
        start_session(db, uid, cat, task, "2026-12-21 09:30+01", "2026-12-21 10:30+01")


def test_back_to_back_sessions_are_fine(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    start_session(db, uid, cat, task, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    start_session(db, uid, cat, task, "2026-12-21 10:00+01", "2026-12-21 11:00+01")


def test_two_users_can_run_timers_at_the_same_time(db):
    for _ in range(2):
        uid = make_user(db)
        cat, task = make_task(db, uid)
        start_session(db, uid, cat, task, "2026-12-21 10:00+01")


def test_only_one_open_break_per_user(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    sid = make_session(db, uid, cat, task, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    make_break(db, uid, task, sid, "2026-12-21 10:00+01")
    with pytest.raises((errors.UniqueViolation, errors.ExclusionViolation)):
        make_break(db, uid, task, sid, "2026-12-21 11:00+01")


def test_break_cannot_overlap_a_work_session(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    sid = make_session(db, uid, cat, task, "2026-12-21 10:00+01", "2026-12-21 11:00+01")
    with pytest.raises(errors.ExclusionViolation):
        make_break(db, uid, task, sid, "2026-12-21 10:30+01", "2026-12-21 10:45+01")


def test_work_session_cannot_overlap_a_break(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    sid = make_session(db, uid, cat, task, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    make_break(db, uid, task, sid, "2026-12-21 10:00+01", "2026-12-21 10:30+01")
    with pytest.raises(errors.ExclusionViolation):
        make_session(db, uid, cat, task, "2026-12-21 10:15+01", "2026-12-21 11:00+01")


def test_pause_and_resume_flow_is_allowed(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    # start work, pause (close session, open break), resume (close break, open session)
    start_session(db, uid, cat, task, "2026-12-21 09:00+01")
    db.execute("update task_sessions set ended_at = '2026-12-21 10:00+01' where user_id = %s", (uid,))
    sid = db.execute("select id from task_sessions where user_id = %s", (uid,)).fetchone()[0]
    make_break(db, uid, task, sid, "2026-12-21 10:00+01")
    db.execute("update break_sessions set ended_at = '2026-12-21 10:15+01' where user_id = %s", (uid,))
    start_session(db, uid, cat, task, "2026-12-21 10:15+01")


def test_break_must_belong_to_a_session_of_the_same_task(db):
    uid = make_user(db)
    cat, task_a = make_task(db, uid)
    task_b = db.execute(
        "insert into tasks (user_id, category_id, title) values (%s, %s, 'Other') returning id",
        (uid, cat),
    ).fetchone()[0]
    sid = make_session(db, uid, cat, task_a, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    with pytest.raises(errors.ForeignKeyViolation):
        make_break(db, uid, task_b, sid, "2026-12-21 10:00+01", "2026-12-21 10:15+01")


def test_recurrence_fields_must_come_together(db):
    uid = make_user(db)
    cat, _ = make_task(db, uid)
    rule = db.execute(
        "insert into recurrence_rules (user_id, freq) values (%s, 'daily') returning id", (uid,)
    ).fetchone()[0]
    with pytest.raises(errors.CheckViolation):
        db.execute(
            "insert into tasks (user_id, category_id, title, recurrence_rule_id) values (%s, %s, 'x', %s)",
            (uid, cat, rule),
        )


def test_signup_function_is_locked_down(db):
    cfg = db.execute(
        "select proconfig from pg_proc where proname = 'handle_new_user'"
    ).fetchone()[0]
    assert any("search_path=" in c for c in cfg)
    can_run = db.execute(
        "select has_function_privilege('authenticated', 'public.handle_new_user()', 'execute')"
    ).fetchone()[0]
    assert can_run is False


def test_deleting_an_auth_user_removes_all_their_data(db):
    uid = make_user(db)
    cat, task = make_task(db, uid)
    rule = db.execute(
        "insert into recurrence_rules (user_id, freq) values (%s, 'daily') returning id", (uid,)
    ).fetchone()[0]
    db.execute(
        "insert into tasks (user_id, category_id, title, recurrence_rule_id, occurrence_date) "
        "values (%s, %s, 'rec', %s, '2026-12-21')", (uid, cat, rule))
    db.execute("insert into subtasks (user_id, task_id, title) values (%s, %s, 's')", (uid, task))
    db.execute(
        "insert into task_schedules (user_id, task_id, start_at, end_at, original_start_at, original_end_at) "
        "values (%s, %s, '2026-12-21 09:00+01', '2026-12-21 10:00+01', '2026-12-21 09:00+01', '2026-12-21 10:00+01')",
        (uid, task))
    db.execute("insert into task_events (user_id, task_id, event_type) values (%s, %s, 'created')", (uid, task))
    sid = make_session(db, uid, cat, task, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    make_break(db, uid, task, sid, "2026-12-21 10:00+01", "2026-12-21 10:15+01")
    habit = db.execute(
        "insert into habits (user_id, name, category_id) values (%s, 'Read', %s) returning id", (uid, cat)
    ).fetchone()[0]
    db.execute("insert into habit_logs (user_id, habit_id, log_date) values (%s, %s, '2026-12-21')", (uid, habit))
    goal = db.execute(
        "insert into goals (user_id, title, metric_type, target_value, start_date, end_date, category_id, habit_id) "
        "values (%s, 'g', 'habit_completions', 5, '2026-12-01', '2026-12-31', %s, %s) returning id",
        (uid, cat, habit),
    ).fetchone()[0]
    db.execute("insert into goal_tasks (goal_id, task_id, user_id) values (%s, %s, %s)", (goal, task, uid))
    db.execute("insert into daily_reviews (user_id, review_date) values (%s, '2026-12-21')", (uid,))
    db.execute("insert into journal_entries (user_id, entry_date, mood) values (%s, '2026-12-21', 4)", (uid,))
    db.execute("insert into notifications (user_id, kind, title) values (%s, 'x', 'y')", (uid,))

    db.execute("delete from auth.users where id = %s", (uid,))

    tables = [
        "profiles", "user_preferences", "categories", "recurrence_rules", "tasks", "subtasks",
        "task_schedules", "task_events", "task_sessions", "break_sessions", "habits",
        "habit_logs", "goals", "goal_tasks", "daily_reviews", "journal_entries", "notifications",
    ]
    for t in tables:
        key = "id" if t == "profiles" else "user_id"
        n = db.execute(f"select count(*) from {t} where {key} = %s", (uid,)).fetchone()[0]
        assert n == 0, f"{t} still has rows"


def test_task_cannot_use_another_users_category(db):
    a, b = make_user(db), make_user(db)
    cat_a, _ = make_task(db, a)
    with pytest.raises(errors.ForeignKeyViolation):
        db.execute(
            "insert into tasks (user_id, category_id, title) values (%s, %s, 'x')", (b, cat_a)
        )


def test_category_with_history_cannot_be_deleted(db):
    uid = make_user(db)
    cat, _ = make_task(db, uid)
    with pytest.raises(errors.ForeignKeyViolation):
        db.execute("delete from categories where id=%s", (cat,))


def test_completed_task_needs_completed_at(db):
    uid = make_user(db)
    cat, _ = make_task(db, uid)
    with pytest.raises(errors.CheckViolation):
        db.execute(
            "insert into tasks (user_id, category_id, title, status) values (%s, %s, 'x', 'completed')",
            (uid, cat),
        )


def test_schedule_end_must_be_after_start(db):
    uid = make_user(db)
    _, task = make_task(db, uid)
    with pytest.raises(errors.CheckViolation):
        db.execute(
            "insert into task_schedules (user_id, task_id, start_at, end_at, original_start_at, original_end_at) "
            "values (%s, %s, '2026-12-21 10:00+01', '2026-12-21 09:00+01', '2026-12-21 10:00+01', '2026-12-21 11:00+01')",
            (uid, task),
        )


def test_one_review_per_day(db):
    uid = make_user(db)
    q = "insert into daily_reviews (user_id, review_date) values (%s, '2026-12-21')"
    db.execute(q, (uid,))
    with pytest.raises(errors.UniqueViolation):
        db.execute(q, (uid,))


def test_row_level_security_hides_other_users_rows(db):
    a, b = make_user(db), make_user(db)
    make_task(db, a)
    make_task(db, b)
    db.execute("set local role authenticated")
    db.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(a),))
    rows = db.execute("select user_id from categories").fetchall()
    assert rows == [(a,)]
    # and cannot write rows for someone else
    with pytest.raises(errors.InsufficientPrivilege):
        db.execute("insert into categories (user_id, name) values (%s, 'Sneaky')", (b,))

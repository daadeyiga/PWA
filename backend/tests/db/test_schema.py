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


@pytest.fixture(scope="module")
def dburl():
    name = f"mp_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    url = make_conninfo(ADMIN_URL, dbname=name)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute((HERE / "stub_auth.sql").read_text())
        c.execute(SCHEMA.read_text())
    yield url
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'drop database "{name}" with (force)')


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
    _, task = make_task(db, uid)
    q = "insert into break_sessions (user_id, task_id, started_at) values (%s, %s, %s::timestamptz)"
    db.execute(q, (uid, task, "2026-12-21 10:00+01"))
    with pytest.raises((errors.UniqueViolation, errors.ExclusionViolation)):
        db.execute(q, (uid, task, "2026-12-21 11:00+01"))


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

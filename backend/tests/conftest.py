import os
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

ADMIN_URL = os.environ.get("TEST_DATABASE_ADMIN_URL")
HERE = Path(__file__).parent
SQL_DIR = HERE.parent / "alembic" / "sql"
SCHEMA_FILES = (
    [Path(os.environ["TEST_SCHEMA_PATH"])] if os.environ.get("TEST_SCHEMA_PATH") else sorted(SQL_DIR.glob("*.sql"))
)


@pytest.fixture(scope="module")
def dburl():
    name = f"mp_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    url = make_conninfo(ADMIN_URL, dbname=name)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute((HERE / "db" / "stub_auth.sql").read_text())
        for f in SCHEMA_FILES:
            c.execute(f.read_text())
    yield url
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'drop database "{name}" with (force)')




USER_TABLES = [
    "profiles", "user_preferences", "categories", "recurrence_rules", "tasks", "subtasks",
    "task_schedules", "task_events", "task_sessions", "break_sessions", "habits",
    "habit_logs", "goals", "goal_tasks", "daily_reviews", "journal_entries", "notifications",
]


def owner_column(table: str) -> str:
    return "id" if table == "profiles" else "user_id"


def seed_full(conn, email: str):
    """Create a user with at least one row in every table. Returns the user id."""
    uid = conn.execute("insert into auth.users (email) values (%s) returning id", (email,)).fetchone()[0]
    cat = conn.execute("insert into categories (user_id, name) values (%s, 'Edu') returning id", (uid,)).fetchone()[0]
    rule = conn.execute("insert into recurrence_rules (user_id, freq) values (%s, 'daily') returning id", (uid,)).fetchone()[0]
    task = conn.execute("insert into tasks (user_id, category_id, title) values (%s, %s, 'T') returning id", (uid, cat)).fetchone()[0]
    conn.execute(
        "insert into tasks (user_id, category_id, title, recurrence_rule_id, occurrence_date) "
        "values (%s, %s, 'rec', %s, '2026-12-21')", (uid, cat, rule))
    conn.execute("insert into subtasks (user_id, task_id, title) values (%s, %s, 's')", (uid, task))
    conn.execute(
        "insert into task_schedules (user_id, task_id, start_at, end_at, original_start_at, original_end_at) "
        "values (%s, %s, '2026-12-21 09:00+01', '2026-12-21 10:00+01', '2026-12-21 09:00+01', '2026-12-21 10:00+01')",
        (uid, task))
    conn.execute("insert into task_events (user_id, task_id, event_type) values (%s, %s, 'created')", (uid, task))
    sid = conn.execute(
        "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
        "values (%s, %s, %s, '2026-12-21 09:00+01', '2026-12-21 10:00+01') returning id", (uid, task, cat)).fetchone()[0]
    conn.execute(
        "insert into break_sessions (user_id, task_id, task_session_id, started_at, ended_at) "
        "values (%s, %s, %s, '2026-12-21 10:00+01', '2026-12-21 10:15+01')", (uid, task, sid))
    habit = conn.execute("insert into habits (user_id, name, category_id) values (%s, 'Read', %s) returning id", (uid, cat)).fetchone()[0]
    conn.execute("insert into habit_logs (user_id, habit_id, log_date) values (%s, %s, '2026-12-21')", (uid, habit))
    goal = conn.execute(
        "insert into goals (user_id, title, metric_type, target_value, start_date, end_date, category_id, habit_id) "
        "values (%s, 'g', 'habit_completions', 5, '2026-12-01', '2026-12-31', %s, %s) returning id", (uid, cat, habit)).fetchone()[0]
    conn.execute("insert into goal_tasks (goal_id, task_id, user_id) values (%s, %s, %s)", (goal, task, uid))
    conn.execute("insert into daily_reviews (user_id, review_date) values (%s, '2026-12-21')", (uid,))
    conn.execute("insert into journal_entries (user_id, entry_date, mood) values (%s, '2026-12-21', 4)", (uid,))
    conn.execute("insert into notifications (user_id, kind, title) values (%s, 'x', 'y')", (uid,))
    return uid

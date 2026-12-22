"""Two real, simultaneous database connections.

Sequential tests cannot show that the locking works: they never have two
transactions in flight at the same time. These tests hold one transaction open
(uncommitted) while a second one tries to write, which is exactly what two
overlapping API requests look like to Postgres.
"""
import threading
import time
import uuid

import psycopg
import pytest
from psycopg import errors

from tests.db.conftest import ADMIN_URL

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")

OVERLAP = (errors.ExclusionViolation, errors.UniqueViolation)


@pytest.fixture
def world(dburl):
    """A committed user, category, task and an earlier closed work session."""
    with psycopg.connect(dburl, autocommit=True) as c:
        uid = c.execute(
            "insert into auth.users (email) values (%s) returning id", (f"{uuid.uuid4().hex}@x.com",)
        ).fetchone()[0]
        cat = c.execute(
            "insert into categories (user_id, name) values (%s, 'Edu') returning id", (uid,)
        ).fetchone()[0]
        task = c.execute(
            "insert into tasks (user_id, category_id, title) values (%s, %s, 'T') returning id",
            (uid, cat),
        ).fetchone()[0]
        early = c.execute(
            "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
            "values (%s, %s, %s, '2026-12-21 08:00+01', '2026-12-21 08:30+01') returning id",
            (uid, task, cat),
        ).fetchone()[0]
    return dict(url=dburl, uid=uid, cat=cat, task=task, early=early)


def insert_session(conn, w, start, end=None):
    conn.execute(
        "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
        "values (%s, %s, %s, %s::timestamptz, %s::timestamptz)",
        (w["uid"], w["task"], w["cat"], start, end),
    )


def insert_break(conn, w, start, end=None):
    conn.execute(
        "insert into break_sessions (user_id, task_id, task_session_id, started_at, ended_at) "
        "values (%s, %s, %s, %s::timestamptz, %s::timestamptz)",
        (w["uid"], w["task"], w["early"], start, end),
    )


def in_thread(url, work):
    """Run work(conn) on its own connection, commit, and report what happened."""
    out = {}

    def run():
        try:
            with psycopg.connect(url) as conn:
                work(conn)
                conn.commit()
            out["ok"] = True
        except Exception as exc:  # noqa: BLE001
            out["error"] = exc

    t = threading.Thread(target=run)
    t.start()
    return t, out


def is_blocked_on_a_lock(url) -> bool:
    with psycopg.connect(url, autocommit=True) as admin:
        return admin.execute(
            "select count(*) from pg_stat_activity where wait_event_type = 'Lock' and datname = current_database()"
        ).fetchone()[0] > 0


def wait_until_blocked(url, thread, seconds=3.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if is_blocked_on_a_lock(url):
            return True
        if not thread.is_alive():
            return False
        time.sleep(0.05)
    return False


def count(url, table, uid):
    with psycopg.connect(url, autocommit=True) as c:
        return c.execute(f"select count(*) from {table} where user_id = %s", (uid,)).fetchone()[0]


def test_break_racing_a_work_session_is_rejected(world):
    w = world
    first = psycopg.connect(w["url"])
    insert_session(first, w, "2026-12-21 09:00+01", "2026-12-21 10:00+01")  # not committed yet
    t, out = in_thread(w["url"], lambda c: insert_break(c, w, "2026-12-21 09:30+01", "2026-12-21 09:45+01"))
    assert wait_until_blocked(w["url"], t), "second request should be waiting for the first"
    first.commit()
    first.close()
    t.join(10)
    assert isinstance(out.get("error"), errors.ExclusionViolation), out
    assert count(w["url"], "break_sessions", w["uid"]) == 0
    assert count(w["url"], "task_sessions", w["uid"]) == 2


def test_work_session_racing_a_break_is_rejected(world):
    w = world
    first = psycopg.connect(w["url"])
    insert_break(first, w, "2026-12-21 09:30+01", "2026-12-21 09:45+01")  # not committed yet
    t, out = in_thread(w["url"], lambda c: insert_session(c, w, "2026-12-21 09:00+01", "2026-12-21 10:00+01"))
    assert wait_until_blocked(w["url"], t)
    first.commit()
    first.close()
    t.join(10)
    assert isinstance(out.get("error"), errors.ExclusionViolation), out
    assert count(w["url"], "task_sessions", w["uid"]) == 1
    assert count(w["url"], "break_sessions", w["uid"]) == 1


def test_two_simultaneous_timer_starts_only_one_wins(world):
    w = world
    first = psycopg.connect(w["url"])
    insert_session(first, w, "2026-12-21 10:00+01")  # open timer, not committed yet
    t, out = in_thread(w["url"], lambda c: insert_session(c, w, "2026-12-21 10:00:05+01"))
    assert wait_until_blocked(w["url"], t)
    first.commit()
    first.close()
    t.join(10)
    assert isinstance(out.get("error"), OVERLAP), out
    with psycopg.connect(w["url"], autocommit=True) as c:
        open_n = c.execute(
            "select count(*) from task_sessions where user_id = %s and ended_at is null", (w["uid"],)
        ).fetchone()[0]
    assert open_n == 1


def test_unrelated_work_and_break_do_not_block_each_other_into_errors(world):
    w = world
    first = psycopg.connect(w["url"])
    insert_session(first, w, "2026-12-21 09:00+01", "2026-12-21 10:00+01")
    t, out = in_thread(w["url"], lambda c: insert_break(c, w, "2026-12-21 11:00+01", "2026-12-21 11:15+01"))
    time.sleep(0.3)
    first.commit()
    first.close()
    t.join(10)
    assert out.get("ok") is True, out


def test_two_users_never_wait_for_each_other(world, dburl):
    w = world
    with psycopg.connect(dburl, autocommit=True) as c:
        other = c.execute(
            "insert into auth.users (email) values (%s) returning id", (f"{uuid.uuid4().hex}@x.com",)
        ).fetchone()[0]
        cat = c.execute(
            "insert into categories (user_id, name) values (%s, 'Edu') returning id", (other,)
        ).fetchone()[0]
        task = c.execute(
            "insert into tasks (user_id, category_id, title) values (%s, %s, 'T') returning id", (other, cat)
        ).fetchone()[0]
    first = psycopg.connect(dburl)
    insert_session(first, w, "2026-12-21 09:00+01")  # user 1 holds an open, uncommitted timer
    started = time.time()
    with psycopg.connect(dburl) as second:  # user 2 starts a timer at the same moment
        second.execute(
            "insert into task_sessions (user_id, task_id, category_id, started_at) "
            "values (%s, %s, %s, '2026-12-21 09:00+01')", (other, task, cat))
        second.commit()
    assert time.time() - started < 2, "user 2 was made to wait for user 1"
    first.rollback()
    first.close()


def test_real_start_timer_flow_does_not_deadlock(world):
    """Starting a timer writes a history row, then the session, in one transaction.
    Two such requests at once must not deadlock (one waits, then fails cleanly)."""
    w = world

    def start_flow(conn, start):
        # the history row takes a share lock on the user's profile row (foreign key)
        conn.execute(
            "insert into task_events (user_id, task_id, event_type) values (%s, %s, 'started')",
            (w["uid"], w["task"]),
        )
        time.sleep(0.4)  # let the other request get to the same point
        insert_session(conn, w, start)

    results = [{}, {}]

    def run(i, start):
        try:
            with psycopg.connect(w["url"]) as conn:
                start_flow(conn, start)
                conn.commit()
            results[i]["ok"] = True
        except Exception as exc:  # noqa: BLE001
            results[i]["error"] = exc

    threads = [
        threading.Thread(target=run, args=(0, "2026-12-21 12:00+01")),
        threading.Thread(target=run, args=(1, "2026-12-21 12:00:05+01")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(15)
    errs = [r["error"] for r in results if "error" in r]
    assert not any(isinstance(e, errors.DeadlockDetected) for e in errs), errs
    assert sum(1 for r in results if r.get("ok")) == 1, results
    assert len(errs) == 1 and isinstance(errs[0], OVERLAP), errs

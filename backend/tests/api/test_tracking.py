import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db, make_session
from app.main import app
from tests.conftest import ADMIN_URL

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")


@pytest.fixture(scope="module")
def engine(dburl):
    eng = create_engine("postgresql+psycopg://", creator=lambda: psycopg.connect(dburl))
    yield eng
    eng.dispose()


@pytest.fixture
def make_user(dburl):
    def _make() -> str:
        with psycopg.connect(dburl, autocommit=True) as c:
            return str(
                c.execute(
                    "insert into auth.users (email) values (%s) returning id", (f"{uuid.uuid4().hex}@x.com",)
                ).fetchone()[0]
            )

    return _make


@pytest.fixture
def client_for(engine):
    def _client(user_id: str) -> TestClient:
        app.dependency_overrides[get_current_user] = lambda: AuthUser(id=user_id, email=None)

        def db():
            session = make_session(engine, user_id)
            try:
                yield session
            finally:
                session.close()

        app.dependency_overrides[get_db] = db
        return TestClient(app)

    yield _client
    app.dependency_overrides.clear()


@pytest.fixture
def me(make_user, client_for):
    uid = make_user()
    return uid, client_for(uid)


def cat(client, name="Business") -> str:
    return next(c["id"] for c in client.get("/categories").json() if c["name"] == name)


def mk(client, title="Write report", **extra) -> dict:
    r = client.post("/tasks", json={"title": title, "category_id": cat(client), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def post(client, path, expect=200, **body):
    r = client.post(path, json=body or None)
    assert r.status_code == expect, f"{path}: {r.status_code} {r.text}"
    return r.json()


def start(client, task_id, expect=200):
    return post(client, "/tracking/start", expect, task_id=task_id)


def state(client):
    return client.get("/tracking/active").json()


def kinds(client, task_id):
    return [e["event_type"] for e in client.get(f"/tasks/{task_id}").json()["events"]]


def test_idle_to_begin_with(me):
    _, c = me
    s = state(c)
    assert s["state"] == "idle" and s["task"] is None and s["today_worked_seconds"] == 0
    assert s["server_now"]


def test_start_marks_the_task_in_progress(me):
    _, c = me
    t = mk(c, estimate_minutes=45)
    s = start(c, t["id"])
    assert s["state"] == "working"
    assert s["task"]["title"] == "Write report" and s["task"]["estimate_minutes"] == 45
    assert s["segment_started_at"]
    assert c.get(f"/tasks/{t['id']}").json()["status"] == "in_progress"
    assert state(c)["state"] == "working"  # a reload (or another device) sees the same thing


def test_only_one_thing_at_a_time(me):
    _, c = me
    a, b = mk(c, "a"), mk(c, "b")
    start(c, a["id"])
    start(c, a["id"], expect=409)
    start(c, b["id"], expect=409)
    post(c, "/tracking/pause")
    start(c, b["id"], expect=409)  # on a break counts as still tracking


def test_cannot_track_closed_missing_or_foreign_tasks(me, make_user, client_for):
    uid, c = me
    done = mk(c, "done")
    c.post(f"/tasks/{done['id']}/complete")
    start(c, done["id"], expect=409)
    gone = mk(c, "gone")
    c.delete(f"/tasks/{gone['id']}")
    start(c, gone["id"], expect=404)
    start(c, str(uuid.uuid4()), expect=404)
    stranger = client_for(make_user())
    foreign = mk(stranger, "theirs")
    c = client_for(uid)
    start(c, foreign["id"], expect=404)


def test_pause_and_resume(me):
    _, c = me
    t = mk(c)
    start(c, t["id"])
    s = post(c, "/tracking/pause")
    assert s["state"] == "break" and s["task"]["id"] == t["id"]
    post(c, "/tracking/pause", expect=409)
    s = post(c, "/tracking/resume")
    assert s["state"] == "working"
    post(c, "/tracking/resume", expect=409)


def test_resume_needs_a_break(me):
    _, c = me
    post(c, "/tracking/resume", expect=409)
    post(c, "/tracking/pause", expect=409)


def test_stop(me):
    _, c = me
    t = mk(c)
    post(c, "/tracking/stop", expect=409)  # nothing running
    start(c, t["id"])
    assert post(c, "/tracking/stop")["state"] == "idle"
    assert c.get(f"/tasks/{t['id']}").json()["status"] == "in_progress"  # stopping is not finishing
    post(c, "/tracking/stop", expect=409)
    start(c, t["id"])  # can start the same task again
    assert state(c)["state"] == "working"


def test_stop_and_complete(me):
    _, c = me
    t = mk(c)
    start(c, t["id"])
    assert post(c, "/tracking/stop", complete=True)["state"] == "idle"
    assert c.get(f"/tasks/{t['id']}").json()["status"] == "completed"
    assert kinds(c, t["id"]).count("stopped") == 1


def test_stop_during_a_break(me):
    _, c = me
    t = mk(c)
    start(c, t["id"])
    post(c, "/tracking/pause")
    assert post(c, "/tracking/stop")["state"] == "idle"
    start(c, t["id"])  # the break was closed, so a new run can begin


def test_history_events(me):
    _, c = me
    t = mk(c)
    start(c, t["id"])
    post(c, "/tracking/pause")
    post(c, "/tracking/resume")
    post(c, "/tracking/stop")
    assert kinds(c, t["id"]) == ["stopped", "resumed", "paused", "started", "created"]


def test_completing_a_task_stops_the_timer(me):
    _, c = me
    t = mk(c)
    start(c, t["id"])
    assert c.post(f"/tasks/{t['id']}/complete").status_code == 200
    assert state(c)["state"] == "idle"


def test_cancelling_or_deleting_a_task_stops_the_timer(me):
    _, c = me
    a, b = mk(c, "a"), mk(c, "b")
    start(c, a["id"])
    c.post(f"/tasks/{a['id']}/cancel")
    assert state(c)["state"] == "idle"
    start(c, b["id"])
    post(c, "/tracking/pause")
    assert c.delete(f"/tasks/{b['id']}").status_code == 204
    assert state(c)["state"] == "idle"


def test_completing_another_task_leaves_the_timer_alone(me):
    _, c = me
    a, b = mk(c, "a"), mk(c, "b")
    start(c, a["id"])
    c.post(f"/tasks/{b['id']}/complete")
    assert state(c)["state"] == "working"


def test_time_adds_up_across_sessions(me, dburl):
    uid, c = me
    t = mk(c)
    with psycopg.connect(dburl, autocommit=True) as conn:
        cat_id = conn.execute("select category_id from tasks where id = %s", (t["id"],)).fetchone()[0]
        for days, minutes in ((5, 60), (4, 30)):  # two finished stretches: 1 h and 30 min
            conn.execute(
                "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
                "values (%s, %s, %s, now() - make_interval(days => %s), now() - make_interval(days => %s) + make_interval(mins => %s))",
                (uid, t["id"], cat_id, days, days, minutes),
            )
    s = start(c, t["id"])
    assert 5400 <= s["task_worked_seconds"] <= 5405
    s = post(c, "/tracking/pause")
    assert 5400 <= s["task_worked_seconds"] <= 5405  # a break adds nothing
    s = post(c, "/tracking/resume")
    assert 5400 <= s["task_worked_seconds"] <= 5405


def test_worked_seconds_for_a_long_run(me, dburl):
    uid, c = me
    t = mk(c)
    start(c, t["id"])
    with psycopg.connect(dburl, autocommit=True) as conn:
        conn.execute(
            "update task_sessions set started_at = now() - interval '2 hours' where user_id = %s and ended_at is null",
            (uid,),
        )
    s = state(c)
    assert 7200 <= s["task_worked_seconds"] <= 7205
    assert 0 < s["today_worked_seconds"] <= 7205  # less than 2 h when the run began before local midnight


def test_today_only_counts_today(me, dburl):
    uid, c = me
    t = mk(c)
    with psycopg.connect(dburl, autocommit=True) as conn:
        cat_id = conn.execute("select category_id from tasks where id = %s", (t["id"],)).fetchone()[0]
        conn.execute(
            "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) "
            "values (%s, %s, %s, now() - interval '3 days', now() - interval '3 days' + interval '1 hour')",
            (uid, t["id"], cat_id),
        )
    s = state(c)
    assert s["today_worked_seconds"] == 0
    start(c, t["id"])
    assert state(c)["task_worked_seconds"] >= 3600  # the old hour still counts for the task


def test_sessions_list_keeps_the_category_of_the_time(me, dburl):
    uid, c = me
    t = mk(c)
    start(c, t["id"])
    post(c, "/tracking/pause")
    post(c, "/tracking/resume")
    post(c, "/tracking/stop")
    c.patch(f"/tasks/{t['id']}", json={"category_id": cat(c, "Personal")})  # moved to another category afterwards
    from datetime import datetime
    from zoneinfo import ZoneInfo

    today = datetime.fromisoformat(state(c)["server_now"]).astimezone(ZoneInfo("Europe/Amsterdam")).date()  # the user's day, not UTC's
    rows = c.get(f"/tracking/sessions?from={today}&to={today}").json()
    assert len(rows) == 2
    assert {r["category_name"] for r in rows} == {"Business"}
    assert all(r["task_title"] == "Write report" and r["ended_at"] for r in rows)
    assert rows[0]["started_at"] > rows[1]["started_at"]  # newest first
    assert sum(r["break_seconds"] for r in rows) >= 0


def test_sessions_range_rules(me):
    _, c = me
    assert c.get("/tracking/sessions?from=2026-12-25&to=2026-12-24").status_code == 422
    assert c.get("/tracking/sessions?from=2026-01-01&to=2026-06-01").status_code == 422


def test_users_are_independent(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    ta = mk(ca, "mine")
    start(ca, ta["id"])
    cb = client_for(b)
    assert state(cb)["state"] == "idle"
    tb = mk(cb, "theirs")
    start(cb, tb["id"])  # both can track at the same time
    post(cb, "/tracking/pause")
    assert state(client_for(a))["state"] == "working"
    assert state(client_for(b))["state"] == "break"


def test_double_click_on_start_creates_one_session(me, dburl):
    uid, c = me
    t = mk(c)
    results = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(lambda: c.post("/tracking/start", json={"task_id": t["id"]}).status_code) for _ in range(4)]
        results = sorted(f.result() for f in futures)
    assert results == [200, 409, 409, 409], results
    with psycopg.connect(dburl) as conn:
        assert conn.execute("select count(*) from task_sessions where user_id = %s", (uid,)).fetchone()[0] == 1


def test_double_click_on_pause_creates_one_break(me, dburl):
    uid, c = me
    t = mk(c)
    start(c, t["id"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        codes = sorted(f.result() for f in [pool.submit(lambda: c.post("/tracking/pause").status_code) for _ in range(4)])
    assert codes == [200, 409, 409, 409], codes
    with psycopg.connect(dburl) as conn:
        assert conn.execute("select count(*) from break_sessions where user_id = %s", (uid,)).fetchone()[0] == 1


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/tracking/active").status_code in (401, 403)
    assert client.post("/tracking/start", json={}).status_code in (401, 403)

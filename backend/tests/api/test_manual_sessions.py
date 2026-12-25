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


from datetime import datetime, timedelta, timezone


def cat(client, name="Business") -> str:
    return next(c["id"] for c in client.get("/categories").json() if c["name"] == name)


def mk(client, title="Write report", category="Business") -> dict:
    r = client.post("/tasks", json={"title": title, "category_id": cat(client, category)})
    assert r.status_code == 201, r.text
    return r.json()


def ago(**kw) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


def add(client, task, start, end, **extra):
    return client.post("/tracking/sessions", json={"task_id": task["id"], "started_at": start, "ended_at": end, **extra})


def test_add_edit_delete_manual(me):
    _, c = me
    t = mk(c)
    r = add(c, t, ago(hours=5), ago(hours=4), note="  forgot to start  ")
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["source"] == "manual" and s["seconds"] == 3600 and s["break_seconds"] == 0 and s["note"] == "forgot to start"
    assert s["category_name"] == "Business" and s["task_title"] == "Write report"

    r = c.patch(f"/tracking/sessions/{s['id']}", json={"ended_at": ago(hours=3, minutes=30), "note": None})
    assert r.status_code == 200, r.text
    assert r.json()["seconds"] == 5400 and r.json()["note"] is None

    assert c.delete(f"/tracking/sessions/{s['id']}").status_code == 204
    assert c.delete(f"/tracking/sessions/{s['id']}").status_code == 404
    rows = c.get("/tracking/sessions", params={"from": date.today() - timedelta(days=2), "to": date.today()}).json()
    assert rows == []


def test_manual_time_validation(me):
    _, c = me
    t = mk(c)
    assert add(c, t, ago(hours=1), ago(hours=2)).status_code == 422  # end before start
    assert add(c, t, ago(hours=1), ago(hours=1)).status_code == 422  # zero length
    future = (datetime.now(timezone.utc) + timedelta(hours=2)).isoformat()
    assert add(c, t, ago(hours=1), future).status_code == 422  # ends in the future
    assert add(c, t, ago(hours=20), ago(hours=1)).status_code == 422  # 19 hours in one go
    assert add(c, t, "2026-12-20T10:00:00", "2026-12-20T11:00:00").status_code == 422  # no time zone given
    assert c.post("/tracking/sessions", json={"task_id": str(uuid.uuid4()), "started_at": ago(hours=2), "ended_at": ago(hours=1)}).status_code == 404
    c.delete(f"/tasks/{t['id']}")
    assert add(c, t, ago(hours=2), ago(hours=1)).status_code == 404  # deleted task


def test_manual_cannot_overlap(me):
    _, c = me
    t, u = mk(c), mk(c, "Other")
    first = add(c, t, ago(hours=6), ago(hours=4)).json()
    assert add(c, u, ago(hours=5), ago(hours=3)).status_code == 409  # overlaps the first, even for another task
    assert add(c, u, ago(hours=4), ago(hours=3)).status_code == 201  # touching is fine
    r = c.patch(f"/tracking/sessions/{first['id']}", json={"ended_at": ago(hours=3, minutes=30)})
    assert r.status_code == 409  # editing into the next one
    assert c.get(f"/tracking/sessions", params={"from": date.today() - timedelta(days=1), "to": date.today()}).json()


def test_manual_cannot_overlap_running_timer(me):
    _, c = me
    t, u = mk(c), mk(c, "Other")
    assert c.post("/tracking/start", json={"task_id": t["id"]}).status_code == 200
    # the timer started just now, so anything ending after that overlaps
    assert add(c, u, ago(minutes=30), (datetime.now(timezone.utc)).isoformat()).status_code == 409
    assert add(c, u, ago(hours=3), ago(hours=2)).status_code == 201


def test_live_sessions_are_not_editable(me):
    _, c = me
    t = mk(c)
    c.post("/tracking/start", json={"task_id": t["id"]})
    c.post("/tracking/pause")
    c.post("/tracking/stop")
    live = [s for s in c.get("/tracking/sessions", params={"from": date.today() - timedelta(days=1), "to": date.today()}).json() if s["source"] == "live"]
    assert live
    sid = live[0]["id"]
    assert c.patch(f"/tracking/sessions/{sid}", json={"note": "x"}).status_code == 409
    assert c.delete(f"/tracking/sessions/{sid}").status_code == 409


def test_move_manual_to_another_task_updates_category(me):
    _, c = me
    a, b = mk(c, "A", "Business"), mk(c, "B", "Education")
    s = add(c, a, ago(hours=3), ago(hours=2)).json()
    r = c.patch(f"/tracking/sessions/{s['id']}", json={"task_id": b["id"]})
    assert r.status_code == 200 and r.json()["category_name"] == "Education" and r.json()["task_title"] == "B"


def test_history_filters(me):
    _, c = me
    a, b = mk(c, "A", "Business"), mk(c, "B", "Education")
    add(c, a, ago(hours=9), ago(hours=8))
    add(c, b, ago(hours=7), ago(hours=6))
    c.post("/tracking/start", json={"task_id": a["id"]})
    c.post("/tracking/stop")
    rng = {"from": date.today() - timedelta(days=1), "to": date.today()}
    get = lambda **p: c.get("/tracking/sessions", params={**rng, **p}).json()
    assert len(get()) == 3
    assert [s["task_title"] for s in get(task_id=b["id"])] == ["B"]
    assert {s["task_title"] for s in get(category_id=cat(c, "Business"))} == {"A"}
    assert len(get(source="manual")) == 2 and len(get(source="live")) == 1
    assert c.get("/tracking/sessions", params={**rng, "source": "other"}).status_code == 422


def test_manual_is_private(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    t = mk(ca)
    s = add(ca, t, ago(hours=3), ago(hours=2)).json()
    cb = client_for(b)
    assert cb.patch(f"/tracking/sessions/{s['id']}", json={"note": "mine now"}).status_code == 404
    assert cb.delete(f"/tracking/sessions/{s['id']}").status_code == 404
    assert add(cb, t, ago(hours=3), ago(hours=2)).status_code == 404  # someone else's task


def test_manual_entry_refreshes_a_saved_review(me):
    _, c = me
    t = mk(c)
    day = (date.today() - timedelta(days=1))
    c.post(f"/reviews/{day}/generate")
    before = c.get(f"/reviews/{day}").json()["work_minutes"]
    start = datetime.combine(day, datetime.min.time(), tzinfo=timezone.utc) + timedelta(hours=10)
    r = add(c, t, start.isoformat(), (start + timedelta(hours=2)).isoformat())
    assert r.status_code == 201, r.text
    after = c.get(f"/reviews/{day}").json()["work_minutes"]
    assert after - before == 120  # the saved review picked up the new time
    c.delete(f"/tracking/sessions/{r.json()['id']}")
    assert c.get(f"/reviews/{day}").json()["work_minutes"] == before

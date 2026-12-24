import uuid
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


def block(client, task_id, start, end=None, expect=201):
    body = {"task_id": task_id, "start_at": start}
    if end:
        body["end_at"] = end
    r = client.post("/schedules", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def day(client, d1, d2=None):
    r = client.get(f"/schedules?from={d1}&to={d2 or d1}")
    assert r.status_code == 200, r.text
    return r.json()


# winter, so Amsterdam is UTC+01:00
A9 = "2026-12-24T09:00:00+01:00"
A10 = "2026-12-24T10:00:00+01:00"
A11 = "2026-12-24T11:00:00+01:00"


def test_create_block_and_default_length(me):
    _, c = me
    t = mk(c)
    b = block(c, t["id"], A9)
    assert b["task_title"] == "Write report"
    assert b["category_color"]
    from datetime import datetime

    start, end = datetime.fromisoformat(b["start_at"]), datetime.fromisoformat(b["end_at"])
    assert (end - start).total_seconds() == 3600  # no estimate: one hour
    t2 = mk(c, "with estimate", estimate_minutes=45)
    b2 = block(c, t2["id"], A9)
    assert (datetime.fromisoformat(b2["end_at"]) - datetime.fromisoformat(b2["start_at"])).total_seconds() == 2700


def test_validation(me):
    _, c = me
    t = mk(c)
    block(c, t["id"], A10, A9, expect=422)  # end before start
    block(c, t["id"], A9, A9, expect=422)  # empty
    block(c, t["id"], "2026-12-24T09:00:00", A10, expect=422)  # no time zone
    block(c, t["id"], A9, "2026-12-25T10:00:01+01:00", expect=422)  # longer than 24 hours
    block(c, str(uuid.uuid4()), A9, expect=404)


def test_only_open_tasks_can_be_planned(me):
    _, c = me
    t = mk(c)
    c.post(f"/tasks/{t['id']}/complete")
    block(c, t["id"], A9, expect=409)
    gone = mk(c, "gone")
    c.delete(f"/tasks/{gone['id']}")
    block(c, gone["id"], A9, expect=404)


def test_list_by_day_uses_the_users_timezone(me):
    _, c = me
    t = mk(c)
    # 23:30 on the 24th in Amsterdam is 22:30 UTC. It belongs to the 24th, not the 25th.
    late = block(c, t["id"], "2026-12-24T23:30:00+01:00", "2026-12-24T23:45:00+01:00")
    # 00:30 on the 25th in Amsterdam is 23:30 UTC on the 24th. It belongs to the 25th.
    early = block(c, t["id"], "2026-12-25T00:30:00+01:00", "2026-12-25T00:45:00+01:00")
    assert [b["id"] for b in day(c, "2026-12-24")] == [late["id"]]
    assert [b["id"] for b in day(c, "2026-12-25")] == [early["id"]]
    assert [b["id"] for b in day(c, "2026-12-24", "2026-12-25")] == [late["id"], early["id"]]
    assert day(c, "2026-12-26") == []


def test_block_crossing_midnight_shows_on_both_days(me):
    _, c = me
    t = mk(c)
    b = block(c, t["id"], "2026-12-24T23:00:00+01:00", "2026-12-25T01:00:00+01:00")
    assert [x["id"] for x in day(c, "2026-12-24")] == [b["id"]]
    assert [x["id"] for x in day(c, "2026-12-25")] == [b["id"]]


def test_range_rules(me):
    _, c = me
    assert c.get("/schedules?from=2026-12-25&to=2026-12-24").status_code == 422
    assert c.get("/schedules?from=2026-01-01&to=2026-06-01").status_code == 422
    assert c.get("/schedules?from=2026-12-24").status_code == 422


def test_overlaps_are_reported_not_blocked(me):
    _, c = me
    a, b, far = mk(c, "a"), mk(c, "b"), mk(c, "far")
    one = block(c, a["id"], A9, A11)
    two = block(c, b["id"], A10, A11)  # overlaps the first: allowed
    assert two["conflicts"] == [one["id"]]
    three = block(c, far["id"], "2026-12-24T14:00:00+01:00", "2026-12-24T15:00:00+01:00")
    blocks = {x["id"]: x for x in day(c, "2026-12-24")}
    assert blocks[one["id"]]["conflicts"] == [two["id"]]
    assert blocks[three["id"]]["conflicts"] == []
    # touching is not overlapping
    touching = block(c, far["id"], A11, "2026-12-24T12:00:00+01:00")
    assert touching["conflicts"] == []


def test_move_keeps_the_original_plan(me):
    _, c = me
    t = mk(c)
    b = block(c, t["id"], A9, A10)
    moved = c.patch(f"/schedules/{b['id']}", json={"start_at": A10, "end_at": A11}).json()
    assert moved["start_at"] != b["start_at"]
    assert moved["original_start_at"] == b["original_start_at"]
    assert moved["original_end_at"] == b["original_end_at"]
    assert c.patch(f"/schedules/{b['id']}", json={"start_at": A11, "end_at": A10}).status_code == 422
    assert c.patch(f"/schedules/{uuid.uuid4()}", json={"start_at": A9, "end_at": A10}).status_code == 404


def test_history_records_planning(me):
    _, c = me
    t = mk(c)
    b = block(c, t["id"], A9, A10)
    c.patch(f"/schedules/{b['id']}", json={"start_at": A10, "end_at": A11})
    c.patch(f"/schedules/{b['id']}", json={"start_at": A10, "end_at": A11})  # same again: nothing new
    assert c.delete(f"/schedules/{b['id']}").status_code == 204
    kinds = [e["event_type"] for e in c.get(f"/tasks/{t['id']}").json()["events"]]
    assert kinds == ["unscheduled", "rescheduled", "scheduled", "created"]
    assert day(c, "2026-12-24") == []
    assert c.delete(f"/schedules/{b['id']}").status_code == 404


def test_deleted_task_blocks_disappear(me):
    _, c = me
    t = mk(c)
    block(c, t["id"], A9, A10)
    c.delete(f"/tasks/{t['id']}")
    assert day(c, "2026-12-24") == []


def test_finished_task_keeps_its_block(me):
    _, c = me
    t = mk(c)
    block(c, t["id"], A9, A10)
    c.post(f"/tasks/{t['id']}/complete")
    got = day(c, "2026-12-24")
    assert [x["task_status"] for x in got] == ["completed"]


def test_users_cannot_see_or_touch_each_others_blocks(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    t = mk(ca)
    blk = block(ca, t["id"], A9, A10)
    cb = client_for(b)
    assert day(cb, "2026-12-24") == []
    assert cb.patch(f"/schedules/{blk['id']}", json={"start_at": A10, "end_at": A11}).status_code == 404
    assert cb.delete(f"/schedules/{blk['id']}").status_code == 404
    block(cb, t["id"], A9, A10, expect=404)  # cannot plan somebody else's task
    assert [x["id"] for x in day(client_for(a), "2026-12-24")] == [blk["id"]]


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/schedules?from=2026-12-24&to=2026-12-24").status_code in (401, 403)
    assert client.post("/schedules", json={}).status_code in (401, 403)

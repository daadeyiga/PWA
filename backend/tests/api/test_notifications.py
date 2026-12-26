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


from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from app.db.session import make_session
from app.services import notifications as svc

AMS = ZoneInfo("Europe/Amsterdam")


def cat(client, name="Business") -> str:
    return next(c["id"] for c in client.get("/categories").json() if c["name"] == name)


def mk(client, title="Write report", **extra) -> dict:
    r = client.post("/tasks", json={"title": title, "category_id": cat(client), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def sql(dburl, query, params=()):
    with psycopg.connect(dburl, autocommit=True) as c:
        c.execute(query, params)


def local(hour: int, minute: int = 0, days_ago: int = 0) -> datetime:
    """A moment on the user's local clock (Amsterdam), as UTC."""
    day = datetime.now(AMS).date() - timedelta(days=days_ago)
    return datetime.combine(day, time(hour, minute), tzinfo=AMS).astimezone(timezone.utc)


def run(engine, uid, now) -> int:
    db = make_session(engine, uid)
    try:
        made = svc.generate_for_user(db, uid, now)
        db.commit()
        return made
    finally:
        db.close()


def titles(client, **params) -> list[str]:
    return [n["title"] for n in client.get("/notifications", params=params).json()]


def seed(dburl, uid, n=3):
    with psycopg.connect(dburl, autocommit=True) as c:
        for i in range(n):
            c.execute("insert into notifications (user_id, kind, title, dedupe_key) values (%s, 'review_ready', %s, %s)", (uid, f"N{i}", f"k{i}"))


def test_api_list_count_read(me, dburl):
    uid, c = me
    assert c.get("/notifications/unread-count").json() == {"count": 0}
    seed(dburl, uid)
    assert c.get("/notifications/unread-count").json() == {"count": 3}
    first = c.get("/notifications").json()[0]
    r = c.post(f"/notifications/{first['id']}/read")
    assert r.status_code == 200 and r.json()["read_at"] is not None
    assert c.post(f"/notifications/{first['id']}/read").status_code == 200  # again is fine
    assert c.get("/notifications/unread-count").json() == {"count": 2}
    assert len(c.get("/notifications", params={"unread_only": True}).json()) == 2
    assert len(c.get("/notifications").json()) == 3  # read ones stay in the list
    assert c.post("/notifications/read-all").json() == {"count": 0}
    assert c.get("/notifications/unread-count").json() == {"count": 0}
    assert c.post(f"/notifications/{uuid.uuid4()}/read").status_code == 404


def test_notifications_are_private(make_user, client_for, dburl):
    a, b = make_user(), make_user()
    seed(dburl, a)
    ca = client_for(a)
    nid = ca.get("/notifications").json()[0]["id"]
    cb = client_for(b)  # one override at a time: from here on requests are made as b
    assert cb.get("/notifications").json() == []
    assert cb.get("/notifications/unread-count").json() == {"count": 0}
    assert cb.post(f"/notifications/{nid}/read").status_code == 404
    assert cb.post("/notifications/read-all").status_code == 200
    ca = client_for(a)
    assert ca.get("/notifications/unread-count").json() == {"count": 3}  # b's read-all did not touch a's


def test_overdue_reminder_once_a_day_and_not_at_night(me, engine):
    uid, c = me
    yesterday = (datetime.now(AMS).date() - timedelta(days=1)).isoformat()
    mk(c, "Late one", due_date=yesterday)
    done = mk(c, "Late but done", due_date=yesterday)
    c.post(f"/tasks/{done['id']}/complete")
    assert run(engine, uid, local(6)) == 0  # too early
    assert run(engine, uid, local(9)) == 1
    assert run(engine, uid, local(15)) == 0  # same day, already told
    assert titles(c) == ["1 task is overdue"]


def test_overdue_reminder_stays_quiet_when_nothing_is_late(me, engine):
    uid, c = me
    mk(c, "Fine", due_date=(datetime.now(AMS).date() + timedelta(days=3)).isoformat())
    mk(c, "No date")
    assert run(engine, uid, local(12)) == 0


def test_habit_reminder_only_in_the_evening_and_only_if_open(me, engine):
    uid, c = me
    h = c.post("/habits", json={"name": "Read"}).json()
    c.post("/habits", json={"name": "Stretch"})
    assert run(engine, uid, local(12)) == 0
    assert run(engine, uid, local(18, 30)) == 1
    assert run(engine, uid, local(19)) == 0
    assert titles(c) == ["2 habits still open today"]
    c.put(f"/habits/{h['id']}/logs/{datetime.now(AMS).date()}", json={"status": "done"})


def test_habit_reminder_skips_when_all_done(me, engine):
    uid, c = me
    h = c.post("/habits", json={"name": "Read"}).json()
    r = c.put(f"/habits/{h['id']}/logs/{datetime.now(AMS).date()}", json={"status": "done"})
    assert r.status_code == 200, r.text
    assert run(engine, uid, local(19)) == 0


def test_habit_reminder_stops_after_end_of_day(me, engine, dburl):
    uid, c = me
    c.post("/habits", json={"name": "Read"})
    sql(dburl, "update user_preferences set end_of_day_time = '20:00:00' where user_id = %s", (uid,))
    assert run(engine, uid, local(21)) == 0


def test_long_timer(me, engine):
    uid, c = me
    t = mk(c)
    c.post("/tracking/start", json={"task_id": t["id"]})
    started = datetime.now(timezone.utc)
    assert run(engine, uid, started + timedelta(hours=1)) == 0
    assert run(engine, uid, started + timedelta(hours=5)) == 1
    assert run(engine, uid, started + timedelta(hours=6)) == 0  # one per session
    n = c.get("/notifications").json()[0]
    assert n["title"] == "Timer has been running for 5 h" and n["body"] == "Write report" and n["related_id"] == t["id"]


def test_block_starting_soon(me, engine):
    uid, c = me
    t, later = mk(c, "Soon"), mk(c, "Later")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    c.post("/schedules", json={"task_id": t["id"], "start_at": (now + timedelta(minutes=10)).isoformat()})
    c.post("/schedules", json={"task_id": later["id"], "start_at": (now + timedelta(hours=3)).isoformat()})
    assert run(engine, uid, now) == 1
    assert run(engine, uid, now + timedelta(minutes=2)) == 0
    assert titles(c) == ["Starting soon: Soon"]


def test_block_for_a_finished_task_is_not_announced(me, engine):
    uid, c = me
    t = mk(c)
    now = datetime.now(timezone.utc).replace(microsecond=0)
    c.post("/schedules", json={"task_id": t["id"], "start_at": (now + timedelta(minutes=10)).isoformat()})
    c.post(f"/tasks/{t['id']}/complete")
    assert run(engine, uid, now) == 0


def test_switched_off_kinds_stay_silent(me, engine):
    uid, c = me
    c.patch("/settings", json={"notification_settings": {"overdue_tasks": False}})
    mk(c, "Late", due_date=(datetime.now(AMS).date() - timedelta(days=2)).isoformat())
    assert run(engine, uid, local(10)) == 0
    c.patch("/settings", json={"notification_settings": {"overdue_tasks": True}})
    assert run(engine, uid, local(10)) == 1  # back on, and it still counts as new


def test_job_announces_the_review_once(me, dburl, engine):
    from app.services import reviews as reviews_svc

    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    reviews_svc.run_daily_job(engine)
    reviews_svc.run_daily_job(engine)
    got = [n for n in c.get("/notifications").json() if n["kind"] == "review_ready"]
    assert len(got) == 2  # yesterday and today, once each
    assert all(n["title"].startswith("Your review for") for n in got)


def test_job_review_notice_respects_the_switch(me, dburl, engine):
    from app.services import reviews as reviews_svc

    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    c.patch("/settings", json={"notification_settings": {"review_ready": False}})
    reviews_svc.run_daily_job(engine)
    assert [n for n in c.get("/notifications").json() if n["kind"] == "review_ready"] == []

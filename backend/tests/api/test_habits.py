import uuid
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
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


def today():
    return datetime.now(ZoneInfo("Europe/Amsterdam")).date()


def mk(client, title="Write report", **extra) -> dict:
    r = client.post("/tasks", json={"title": title, "category_id": extra.pop("category_id", None) or cat(client), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def habit(client, name="Read", expect=201, **extra):
    r = client.post("/habits", json={"name": name, **extra})
    assert r.status_code == expect, r.text
    return r.json()


def tick(client, hid, day, expect=200, **body):
    r = client.put(f"/habits/{hid}/logs/{day}", json=body or None)
    assert r.status_code == expect, r.text
    return r.json()


def get(client, hid):
    return next(h for h in client.get("/habits?include_archived=true").json() if h["id"] == hid)


def age(dburl, hid, days):
    """Pretend the habit was created `days` ago."""
    with psycopg.connect(dburl, autocommit=True) as c:
        c.execute("update habits set created_at = now() - make_interval(days => %s) where id = %s", (days, hid))


def test_create_defaults(me):
    _, c = me
    h = habit(c, "  Read  ")
    assert h["name"] == "Read" and h["schedule_days"] == [1, 2, 3, 4, 5, 6, 7]
    assert h["streak"] == 0 and h["today"] == "pending" and h["rate_30"] is None
    assert len(h["week"]) == 7 and h["week"][-1]["date"] == str(today())


def test_validation(me, make_user, client_for):
    uid, c = me
    habit(c, "", expect=422)
    habit(c, "x" * 81, expect=422)
    habit(c, "A", schedule_days=[], expect=422)
    habit(c, "A", schedule_days=[0, 1], expect=422)
    habit(c, "A", schedule_days=[8], expect=422)
    assert habit(c, "A", schedule_days=[5, 1, 1, 3])["schedule_days"] == [1, 3, 5]
    habit(c, "A", category_id=str(uuid.uuid4()), expect=400)
    other = cat(c, "Other")
    c.post(f"/categories/{other}/archive")
    habit(c, "A", category_id=other, expect=400)
    foreign = cat(client_for(make_user()))
    habit(client_for(uid), "A", category_id=foreign, expect=400)


def test_category_shows_up(me):
    _, c = me
    h = habit(c, "Gym", category_id=cat(c, "Health and Fitness"))
    assert h["category_name"] == "Health and Fitness" and h["category_color"]


def test_tick_today_and_untick(me):
    _, c = me
    h = habit(c)
    t = tick(c, h["id"], today())
    assert t["today"] == "done" and t["streak"] == 1 and t["week"][-1]["state"] == "done"
    assert tick(c, h["id"], today())["streak"] == 1  # twice is fine
    s = tick(c, h["id"], today(), status="skipped")  # changing your mind
    assert s["today"] == "skipped" and s["streak"] == 0
    r = c.delete(f"/habits/{h['id']}/logs/{today()}").json()
    assert r["today"] == "pending"
    assert c.delete(f"/habits/{h['id']}/logs/{today()}").status_code == 200  # nothing to remove: still fine


def test_cannot_log_the_future_or_ancient_days(me):
    _, c = me
    h = habit(c)
    tick(c, h["id"], today() + timedelta(days=1), expect=422)
    tick(c, h["id"], today() - timedelta(days=400), expect=422)
    r = c.put(f"/habits/{h['id']}/logs/{today()}", json={"status": "later"})
    assert r.status_code == 422
    tick(c, str(uuid.uuid4()), today(), expect=404)


def test_streak_and_week_from_the_past(me, dburl):
    _, c = me
    h = habit(c)
    age(dburl, h["id"], 10)
    for back in (1, 2, 3, 5):  # day 4 back is missed
        tick(c, h["id"], today() - timedelta(days=back))
    g = get(c, h["id"])
    assert g["streak"] == 3 and g["best_streak"] == 3
    states = [d["state"] for d in g["week"]]
    # oldest first: 6,5,4,3,2,1 days back, then today
    assert states == ["missed", "done", "missed", "done", "done", "done", "pending"]
    tick(c, h["id"], today())
    assert get(c, h["id"])["streak"] == 4


def test_rate_over_30_days(me, dburl):
    _, c = me
    h = habit(c)
    age(dburl, h["id"], 10)
    for back in range(1, 9):  # 8 of the 10 past days (back 1..10 with 9 and 10 missed)
        tick(c, h["id"], today() - timedelta(days=back))
    g = get(c, h["id"])
    # the habit started 10 days ago: days 10 back to yesterday = 10 days, 8 done, 2 missed
    assert round(g["rate_30"], 3) == 0.8


def test_days_not_in_the_schedule_are_neutral(me):
    _, c = me
    other_days = [d for d in range(1, 8) if d != today().isoweekday()]
    h = habit(c, "Not today", schedule_days=other_days)
    assert h["today"] == "not_scheduled" and h["streak"] == 0


def test_skipped_days_are_excused(me, dburl):
    _, c = me
    h = habit(c)
    age(dburl, h["id"], 5)
    tick(c, h["id"], today() - timedelta(days=1))
    tick(c, h["id"], today() - timedelta(days=2), status="skipped")
    tick(c, h["id"], today() - timedelta(days=3))
    assert get(c, h["id"])["streak"] == 2


def test_update_and_archive(me):
    _, c = me
    h = habit(c)
    u = c.patch(f"/habits/{h['id']}", json={"name": "Read daily", "schedule_days": [1, 2]}).json()
    assert u["name"] == "Read daily" and u["schedule_days"] == [1, 2]
    assert c.patch(f"/habits/{h['id']}", json={"name": None}).status_code == 422
    assert c.patch(f"/habits/{h['id']}", json={"category_id": str(uuid.uuid4())}).status_code == 400
    assert c.post(f"/habits/{h['id']}/archive").json()["archived_at"]
    assert c.get("/habits").json() == []
    assert len(c.get("/habits?include_archived=true").json()) == 1
    tick(c, h["id"], today(), expect=409)  # restore first
    assert c.post(f"/habits/{h['id']}/restore").json()["archived_at"] is None
    tick(c, h["id"], today())


def test_heatmap(me):
    _, c = me
    a, b = habit(c, "a"), habit(c, "b")
    tick(c, a["id"], today())
    days = c.get("/habits/heatmap?weeks=2").json()
    assert len(days) == 14 and days[-1]["date"] == str(today())
    assert days[-1] == {"date": str(today()), "due": 2, "done": 1}
    assert days[0]["due"] == 0  # before the habits existed
    assert c.get("/habits/heatmap?weeks=0").status_code == 422
    assert c.get("/habits/heatmap?weeks=53").status_code == 422
    c.post(f"/habits/{b['id']}/archive")
    assert c.get("/habits/heatmap?weeks=1").json()[-1]["due"] == 1


def test_users_are_isolated(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    h = habit(ca, "mine")
    cb = client_for(b)
    assert cb.get("/habits").json() == []
    tick(cb, h["id"], today(), expect=404)
    assert cb.patch(f"/habits/{h['id']}", json={"name": "x"}).status_code == 404
    assert cb.post(f"/habits/{h['id']}/archive").status_code == 404
    assert cb.delete(f"/habits/{h['id']}/logs/{today()}").status_code == 404
    assert cb.get("/habits/heatmap").json()[-1]["due"] == 0


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/habits").status_code in (401, 403)
    assert client.put(f"/habits/{uuid.uuid4()}/logs/{today()}").status_code in (401, 403)


def test_archiving_a_category_moves_its_habits(me):
    _, c = me
    gym = cat(c, "Health and Fitness")
    h = habit(c, "Gym", category_id=gym)
    r = c.post(f"/categories/{gym}/archive")
    assert r.status_code == 409  # it still has a habit
    ok = c.post(f"/categories/{gym}/archive", json={"reassign_to": cat(c, "Personal")})
    assert ok.status_code == 200
    assert get(c, h["id"])["category_name"] == "Personal"


def test_reassign_target_is_harmless_when_nothing_needs_moving(me):
    _, c = me
    r = c.post(f"/categories/{cat(c, 'Leisure')}/archive", json={"reassign_to": cat(c, "Personal")})
    assert r.status_code == 200

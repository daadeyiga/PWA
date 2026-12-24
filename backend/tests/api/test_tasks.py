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
    body = {"title": title, "category_id": extra.pop("category_id", None) or cat(client), **extra}
    r = client.post("/tasks", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def titles(r) -> list[str]:
    assert r.status_code == 200, r.text
    return [t["title"] for t in r.json()]


# ---------- create and validate ----------


def test_create_task_with_defaults(me):
    _, c = me
    t = mk(c)
    assert t["status"] == "todo"
    assert t["priority"] == "medium"
    assert t["category_name"] == "Business"
    assert t["category_color"]
    assert t["is_overdue"] is False
    assert t["completed_at"] is None


def test_title_is_trimmed_and_required(me):
    _, c = me
    assert mk(c, "  hello  ")["title"] == "hello"
    for bad in ("", "   ", "x" * 201):
        r = c.post("/tasks", json={"title": bad, "category_id": cat(c)})
        assert r.status_code == 422


def test_validation_of_priority_and_estimate(me):
    _, c = me
    base = {"title": "T", "category_id": cat(c)}
    assert c.post("/tasks", json={**base, "priority": "urgent"}).status_code == 422
    assert c.post("/tasks", json={**base, "estimate_minutes": 0}).status_code == 422
    assert c.post("/tasks", json={**base, "estimate_minutes": 1441}).status_code == 422
    assert c.post("/tasks", json={**base, "estimate_minutes": 90}).status_code == 201


def test_category_must_exist_and_be_active(me, make_user, client_for):
    uid, c = me
    assert c.post("/tasks", json={"title": "T", "category_id": str(uuid.uuid4())}).status_code == 400
    # an archived category is refused
    other = cat(c, "Other")
    assert c.post(f"/categories/{other}/archive").status_code == 200
    assert c.post("/tasks", json={"title": "T", "category_id": other}).status_code == 400
    # somebody else's category is refused
    stranger = make_user()
    foreign = cat(client_for(stranger))
    c = client_for(uid)
    assert c.post("/tasks", json={"title": "T", "category_id": foreign}).status_code == 400


# ---------- listing ----------


def test_list_filters_by_status_and_category(me):
    _, c = me
    a = mk(c, "a")
    mk(c, "b", category_id=cat(c, "Personal"))
    c.post(f"/tasks/{a['id']}/complete")
    assert titles(c.get("/tasks?status=todo")) == ["b"]
    assert titles(c.get("/tasks?status=completed")) == ["a"]
    assert sorted(titles(c.get("/tasks?status=todo&status=completed"))) == ["a", "b"]
    assert titles(c.get(f"/tasks?category_id={cat(c, 'Personal')}")) == ["b"]


def test_search_is_case_insensitive_and_literal(me):
    _, c = me
    mk(c, "Buy Milk", notes="from the shop")
    mk(c, "100% done")
    mk(c, "plain")
    assert titles(c.get("/tasks?q=milk")) == ["Buy Milk"]
    assert titles(c.get("/tasks?q=SHOP")) == ["Buy Milk"]
    assert titles(c.get("/tasks?q=%25")) == ["100% done"]  # a literal percent sign, not a wildcard
    assert titles(c.get("/tasks?q=_")) == []  # underscore is not a wildcard either


def test_due_date_range_and_overdue(me):
    _, c = me
    today = date.today()
    mk(c, "old", due_date=(today - timedelta(days=30)).isoformat())
    mk(c, "soon", due_date=(today + timedelta(days=3)).isoformat())
    mk(c, "never")
    done = mk(c, "old done", due_date=(today - timedelta(days=30)).isoformat())
    c.post(f"/tasks/{done['id']}/complete")

    assert titles(c.get("/tasks?overdue=true")) == ["old"]  # finished tasks are never overdue
    r = c.get(f"/tasks?due_from={today}&due_to={today + timedelta(days=7)}")
    assert titles(r) == ["soon"]
    flags = {t["title"]: t["is_overdue"] for t in c.get("/tasks").json()}
    assert flags == {"old": True, "soon": False, "never": False, "old done": False}


def test_sort_by_priority_and_nulls_last(me):
    _, c = me
    mk(c, "low", priority="low")
    mk(c, "high", priority="high")
    mk(c, "mid", priority="medium")
    assert titles(c.get("/tasks?sort=priority&descending=true")) == ["high", "mid", "low"]
    assert titles(c.get("/tasks?sort=priority")) == ["low", "mid", "high"]

    due = date.today().isoformat()
    mk(c, "dated", due_date=due)
    assert titles(c.get("/tasks?sort=due_date"))[0] == "dated"  # tasks without a date go last
    assert titles(c.get("/tasks?sort=due_date&descending=true"))[0] == "dated"


def test_pagination(me):
    _, c = me
    for i in range(5):
        mk(c, f"t{i}")
    page1 = titles(c.get("/tasks?sort=title&limit=2"))
    page2 = titles(c.get("/tasks?sort=title&limit=2&offset=2"))
    assert page1 == ["t0", "t1"] and page2 == ["t2", "t3"]
    assert c.get("/tasks?limit=0").status_code == 422
    assert c.get("/tasks?limit=201").status_code == 422


# ---------- status changes ----------


def test_complete_cancel_reopen_flow(me):
    _, c = me
    t = mk(c)
    done = c.post(f"/tasks/{t['id']}/complete").json()
    assert done["status"] == "completed" and done["completed_at"]
    again = c.post(f"/tasks/{t['id']}/complete").json()  # doing it twice is fine
    assert again["completed_at"] == done["completed_at"]

    assert c.post(f"/tasks/{t['id']}/cancel").status_code == 409  # finished tasks cannot be cancelled
    back = c.post(f"/tasks/{t['id']}/reopen").json()
    assert back["status"] == "todo" and back["completed_at"] is None

    cancelled = c.post(f"/tasks/{t['id']}/cancel").json()
    assert cancelled["status"] == "cancelled" and cancelled["completed_at"] is None
    assert c.post(f"/tasks/{t['id']}/complete").status_code == 409  # reopen first
    assert c.post(f"/tasks/{t['id']}/reopen").json()["status"] == "todo"
    assert c.post(f"/tasks/{t['id']}/reopen").json()["status"] == "todo"  # already open: nothing to do


def test_events_record_the_history(me):
    _, c = me
    t = mk(c, "history")
    c.patch(f"/tasks/{t['id']}", json={"priority": "high"})
    c.post(f"/tasks/{t['id']}/complete")
    c.post(f"/tasks/{t['id']}/reopen")
    detail = c.get(f"/tasks/{t['id']}").json()
    kinds = [e["event_type"] for e in detail["events"]]
    assert kinds == ["reopened", "completed", "updated", "created"]  # newest first
    updated = next(e for e in detail["events"] if e["event_type"] == "updated")
    assert updated["data"]["priority"] == {"from": "medium", "to": "high"}


# ---------- update ----------


def test_update_changes_only_what_is_sent(me):
    _, c = me
    t = mk(c, "keep", notes="n", priority="low")
    r = c.patch(f"/tasks/{t['id']}", json={"title": "renamed"}).json()
    assert r["title"] == "renamed" and r["notes"] == "n" and r["priority"] == "low"


def test_update_can_clear_optional_fields(me):
    _, c = me
    t = mk(c, notes="n", due_date=date.today().isoformat(), estimate_minutes=30)
    r = c.patch(f"/tasks/{t['id']}", json={"notes": None, "due_date": None, "estimate_minutes": None}).json()
    assert r["notes"] is None and r["due_date"] is None and r["estimate_minutes"] is None


def test_update_refuses_nulls_for_required_fields(me):
    _, c = me
    t = mk(c)
    for field in ("title", "category_id", "priority"):
        assert c.patch(f"/tasks/{t['id']}", json={field: None}).status_code == 422


def test_update_category_rules(me):
    _, c = me
    t = mk(c)
    personal = cat(c, "Personal")
    assert c.patch(f"/tasks/{t['id']}", json={"category_id": personal}).json()["category_name"] == "Personal"
    assert c.patch(f"/tasks/{t['id']}", json={"category_id": str(uuid.uuid4())}).status_code == 400


def test_no_change_records_no_event(me):
    _, c = me
    t = mk(c, priority="high")
    c.patch(f"/tasks/{t['id']}", json={"priority": "high"})
    kinds = [e["event_type"] for e in c.get(f"/tasks/{t['id']}").json()["events"]]
    assert kinds == ["created"]


# ---------- delete ----------


def test_delete_is_soft_and_hides_the_task(me, dburl):
    uid, c = me
    t = mk(c)
    assert c.delete(f"/tasks/{t['id']}").status_code == 204
    assert c.get(f"/tasks/{t['id']}").status_code == 404
    assert c.patch(f"/tasks/{t['id']}", json={"title": "x"}).status_code == 404
    assert c.post(f"/tasks/{t['id']}/complete").status_code == 404
    assert c.delete(f"/tasks/{t['id']}").status_code == 404
    assert titles(c.get("/tasks")) == []
    with psycopg.connect(dburl) as conn:  # the row is still there
        row = conn.execute("select deleted_at from tasks where id = %s", (t["id"],)).fetchone()
        assert row[0] is not None


# ---------- isolation and login ----------


def test_users_cannot_see_or_touch_each_others_tasks(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    t = mk(ca, "secret")
    cb = client_for(b)
    assert titles(cb.get("/tasks")) == []
    assert cb.get(f"/tasks/{t['id']}").status_code == 404
    assert cb.patch(f"/tasks/{t['id']}", json={"title": "hacked"}).status_code == 404
    assert cb.post(f"/tasks/{t['id']}/complete").status_code == 404
    assert cb.delete(f"/tasks/{t['id']}").status_code == 404
    ca = client_for(a)
    assert ca.get(f"/tasks/{t['id']}").json()["title"] == "secret"


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/tasks").status_code in (401, 403)
    assert client.post("/tasks", json={}).status_code in (401, 403)

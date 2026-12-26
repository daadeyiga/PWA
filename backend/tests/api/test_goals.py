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


def goal(client, expect=201, **extra):
    body = {
        "title": "Finish 2 tasks",
        "metric_type": "tasks_completed",
        "target_value": 2,
        "start_date": str(today() - timedelta(days=3)),
        "end_date": str(today() + timedelta(days=3)),
        **extra,
    }
    r = client.post("/goals", json=body)
    assert r.status_code == expect, r.text
    return r.json()


def fresh(client, gid):
    return client.get(f"/goals/{gid}").json()


def done(client, title="t", **extra):
    t = mk(client, title, **extra)
    assert client.post(f"/tasks/{t['id']}/complete").status_code == 200
    return t


def add_session(dburl, uid, task_id, hours_ago_start, hours_ago_end):
    with psycopg.connect(dburl, autocommit=True) as c:
        cat_id = c.execute("select category_id from tasks where id = %s", (task_id,)).fetchone()[0]
        c.execute(
            "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) values "
            "(%s, %s, %s, now() - make_interval(hours => %s), now() - make_interval(hours => %s))",
            (uid, task_id, cat_id, hours_ago_start, hours_ago_end),
        )


def test_create_and_derived_fields(me):
    _, c = me
    g = goal(c)
    assert g["status"] == "in_progress" and g["current_value"] == 0 and g["percent"] == 0
    assert g["period"] == "weekly" and g["days_left"] == 4
    assert g["remaining"] == 2 and g["per_day_needed"] == 0.5
    assert g["linked_tasks"] == []


def test_periods(me):
    _, c = me
    t = today()
    for days, period in ((0, "daily"), (6, "weekly"), (7, "monthly"), (30, "monthly"), (31, "long_term")):
        g = goal(c, start_date=str(t), end_date=str(t + timedelta(days=days)))
        assert g["period"] == period, (days, period)


def test_validation(me):
    _, c = me
    t = today()
    goal(c, expect=422, title="")
    goal(c, expect=422, target_value=0)
    goal(c, expect=422, target_value=-1)
    goal(c, expect=422, end_date=str(t - timedelta(days=10)), start_date=str(t))
    goal(c, expect=422, target_value=2.5)  # a count must be whole
    goal(c, expect=201, metric_type="hours_logged", target_value=2.5)
    goal(c, expect=422, habit_id=str(uuid.uuid4()))  # only habit goals take a habit
    goal(c, expect=400, category_id=str(uuid.uuid4()))
    goal(c, expect=422, metric_type="coffee")
    goal(c, expect=422, start_date=str(t), end_date=str(t + timedelta(days=4000)))


def test_tasks_completed_counts_and_completes(me):
    _, c = me
    g = goal(c)
    done(c, "a")
    g1 = fresh(c, g["id"])
    assert g1["current_value"] == 1 and g1["percent"] == 50 and g1["remaining"] == 1
    done(c, "b")
    g2 = fresh(c, g["id"])
    assert g2["status"] == "completed" and g2["percent"] == 100 and g2["per_day_needed"] is None
    done(c, "c")
    assert fresh(c, g["id"])["percent"] == 150  # can go past the target


def test_reopening_a_task_takes_it_back_out(me):
    _, c = me
    g = goal(c, target_value=1)
    t = done(c)
    assert fresh(c, g["id"])["status"] == "completed"
    c.post(f"/tasks/{t['id']}/reopen")
    assert fresh(c, g["id"])["status"] == "in_progress"


def test_only_tasks_finished_inside_the_dates_count(me, dburl):
    _, c = me
    g = goal(c)
    old = done(c, "old")
    with psycopg.connect(dburl, autocommit=True) as conn:
        conn.execute("update tasks set completed_at = now() - interval '30 days' where id = %s", (old["id"],))
    gone = done(c, "deleted")
    c.delete(f"/tasks/{gone['id']}")
    assert fresh(c, g["id"])["current_value"] == 0


def test_category_filter(me):
    _, c = me
    g = goal(c, category_id=cat(c, "Personal"))
    done(c, "business one")
    assert fresh(c, g["id"])["current_value"] == 0
    done(c, "personal one", category_id=cat(c, "Personal"))
    out = fresh(c, g["id"])
    assert out["current_value"] == 1 and out["category_name"] == "Personal"


def test_linked_tasks_are_the_scope(me):
    _, c = me
    g = goal(c)
    a, b = mk(c, "a"), mk(c, "b")
    assert c.put(f"/goals/{g['id']}/tasks/{a['id']}").json()["linked_tasks"][0]["title"] == "a"
    assert len(c.put(f"/goals/{g['id']}/tasks/{a['id']}").json()["linked_tasks"]) == 1  # twice is fine
    c.post(f"/tasks/{a['id']}/complete")
    c.post(f"/tasks/{b['id']}/complete")
    assert fresh(c, g["id"])["current_value"] == 1  # b is not linked
    out = c.delete(f"/goals/{g['id']}/tasks/{a['id']}").json()
    assert out["linked_tasks"] == [] and out["current_value"] == 2  # no scope left: everything counts
    assert c.delete(f"/goals/{g['id']}/tasks/{a['id']}").status_code == 200


def test_category_and_links_add_together(me):
    _, c = me
    g = goal(c, category_id=cat(c, "Personal"))
    extra = done(c, "extra business task")
    done(c, "personal", category_id=cat(c, "Personal"))
    done(c, "unrelated business")
    c.put(f"/goals/{g['id']}/tasks/{extra['id']}")
    assert fresh(c, g["id"])["current_value"] == 2


def test_link_rules(me):
    _, c = me
    g = goal(c)
    assert c.put(f"/goals/{g['id']}/tasks/{uuid.uuid4()}").status_code == 404
    t = mk(c)
    c.delete(f"/tasks/{t['id']}")
    assert c.put(f"/goals/{g['id']}/tasks/{t['id']}").status_code == 404
    hg = goal(c, metric_type="habit_completions", target_value=3)
    assert c.put(f"/goals/{hg['id']}/tasks/{mk(c)['id']}").status_code == 409
    assert c.put(f"/goals/{uuid.uuid4()}/tasks/{mk(c)['id']}").status_code == 404


def test_deleted_linked_tasks_disappear_from_the_list(me):
    _, c = me
    g = goal(c)
    t = mk(c)
    c.put(f"/goals/{g['id']}/tasks/{t['id']}")
    c.delete(f"/tasks/{t['id']}")
    assert fresh(c, g["id"])["linked_tasks"] == []


def test_hours_logged(me, dburl):
    uid, c = me
    t = mk(c)
    g = goal(c, metric_type="hours_logged", target_value=5)
    add_session(dburl, uid, t["id"], 3, 1)  # two hours, finished
    out = fresh(c, g["id"])
    assert out["current_value"] == 2.0 and out["percent"] == 40 and out["remaining"] == 3.0
    assert out["per_day_needed"] == 0.75  # 3 h over 4 days


def test_hours_use_the_category_the_work_was_done_under(me, dburl):
    uid, c = me
    t = mk(c)
    add_session(dburl, uid, t["id"], 3, 1)
    g = goal(c, metric_type="hours_logged", target_value=5, category_id=cat(c, "Business"))
    c.patch(f"/tasks/{t['id']}", json={"category_id": cat(c, "Personal")})  # moved afterwards
    assert fresh(c, g["id"])["current_value"] == 2.0
    other = goal(c, metric_type="hours_logged", target_value=5, category_id=cat(c, "Personal"))
    assert fresh(c, other["id"])["current_value"] == 0


def test_hours_include_a_running_timer_and_clip_to_the_dates(me, dburl):
    uid, c = me
    t = mk(c)
    # a stretch from 3 days before the goal until 1 hour into its first day does not count in full
    g = goal(c, metric_type="hours_logged", target_value=5, start_date=str(today()), end_date=str(today()))
    add_session(dburl, uid, t["id"], 24 * 6, 24 * 6 - 2)  # six days ago
    assert fresh(c, g["id"])["current_value"] == 0
    r = c.post("/tracking/start", json={"task_id": t["id"]})
    assert r.status_code == 200
    with psycopg.connect(dburl, autocommit=True) as conn:
        conn.execute("update task_sessions set started_at = now() - interval '30 minutes' where user_id = %s and ended_at is null", (uid,))
    out = fresh(c, g["id"])
    # the goal covers one local day, so a timer that began before local midnight is clipped to it
    midnight = datetime.combine(today(), datetime.min.time(), tzinfo=ZoneInfo("Europe/Amsterdam"))
    expected = min(30, (datetime.now(ZoneInfo("Europe/Amsterdam")) - midnight).total_seconds() / 60) / 60
    assert abs(out["current_value"] - expected) < 0.02


def test_hours_scoped_to_linked_tasks(me, dburl):
    uid, c = me
    a, b = mk(c, "a"), mk(c, "b")
    add_session(dburl, uid, a["id"], 6, 5)
    add_session(dburl, uid, b["id"], 3, 1)
    g = goal(c, metric_type="hours_logged", target_value=10)
    c.put(f"/goals/{g['id']}/tasks/{b['id']}")
    assert fresh(c, g["id"])["current_value"] == 2.0


def test_habit_goals(me):
    _, c = me
    h1 = c.post("/habits", json={"name": "Read", "category_id": cat(c, "Education")}).json()
    h2 = c.post("/habits", json={"name": "Walk"}).json()
    for h in (h1, h2):
        c.put(f"/habits/{h['id']}/logs/{today()}")
    c.put(f"/habits/{h2['id']}/logs/{today() - timedelta(days=1)}")
    c.put(f"/habits/{h2['id']}/logs/{today() - timedelta(days=2)}", json={"status": "skipped"})  # skipped does not count
    everything = goal(c, metric_type="habit_completions", target_value=10)
    assert fresh(c, everything["id"])["current_value"] == 3
    one = goal(c, metric_type="habit_completions", target_value=10, habit_id=h2["id"])
    out = fresh(c, one["id"])
    assert out["current_value"] == 2 and out["habit_name"] == "Walk"
    by_cat = goal(c, metric_type="habit_completions", target_value=10, category_id=cat(c, "Education"))
    assert fresh(c, by_cat["id"])["current_value"] == 1
    c.post(f"/habits/{h1['id']}/archive")
    goal(c, expect=400, metric_type="habit_completions", target_value=1, habit_id=h1["id"])


def test_overdue_and_completed_in_the_past(me):
    _, c = me
    t = today()
    past = dict(start_date=str(t - timedelta(days=10)), end_date=str(t - timedelta(days=5)))
    missed = goal(c, **past)
    assert missed["status"] == "overdue" and missed["days_left"] == 0 and missed["per_day_needed"] is None
    future = goal(c, start_date=str(t + timedelta(days=2)), end_date=str(t + timedelta(days=9)))
    assert future["status"] == "in_progress" and future["days_left"] == 8  # the whole span, it has not started


def test_list_filters(me):
    _, c = me
    t = today()
    a = goal(c, title="week")
    done(c, "x")
    done(c, "y")  # a is now completed
    goal(c, title="late", start_date=str(t - timedelta(days=10)), end_date=str(t - timedelta(days=5)), target_value=9)
    goal(c, title="year", start_date=str(t), end_date=str(t + timedelta(days=200)), target_value=9)
    titles = lambda q: sorted(g["title"] for g in c.get(f"/goals{q}").json())  # noqa: E731
    assert titles("") == ["late", "week", "year"]
    assert titles("?status=completed") == ["week"]
    assert titles("?status=overdue") == ["late"]
    assert titles("?status=in_progress") == ["year"]
    assert titles("?period=long_term") == ["year"]
    assert titles("?period=weekly") == ["late", "week"]
    assert c.get("/goals?status=nope").status_code == 422
    assert fresh(c, a["id"])["status"] == "completed"


def test_update(me):
    _, c = me
    g = goal(c)
    out = c.patch(f"/goals/{g['id']}", json={"title": "New", "target_value": 4}).json()
    assert out["title"] == "New" and out["target_value"] == 4 and out["remaining"] == 4
    assert c.patch(f"/goals/{g['id']}", json={"title": None}).status_code == 422
    bad = c.patch(f"/goals/{g['id']}", json={"end_date": str(today() - timedelta(days=30))})
    assert bad.status_code == 422
    assert fresh(c, g["id"])["end_date"] == g["end_date"]  # nothing saved
    assert c.patch(f"/goals/{g['id']}", json={"habit_id": str(uuid.uuid4())}).status_code == 422
    assert c.patch(f"/goals/{uuid.uuid4()}", json={"title": "x"}).status_code == 404
    hg = goal(c, metric_type="habit_completions", target_value=3)
    assert c.patch(f"/goals/{hg['id']}", json={"target_value": 2.5}).status_code == 422


def test_archive_and_restore(me):
    _, c = me
    g = goal(c)
    assert c.post(f"/goals/{g['id']}/archive").json()["archived_at"]
    assert c.get("/goals").json() == []
    assert len(c.get("/goals?include_archived=true").json()) == 1
    assert c.post(f"/goals/{g['id']}/restore").json()["archived_at"] is None


def test_users_are_isolated(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    g = goal(ca)
    t = mk(ca)
    cb = client_for(b)
    assert cb.get("/goals").json() == []
    assert cb.get(f"/goals/{g['id']}").status_code == 404
    assert cb.patch(f"/goals/{g['id']}", json={"title": "x"}).status_code == 404
    assert cb.put(f"/goals/{g['id']}/tasks/{t['id']}").status_code == 404
    mine = mk(cb, "mine")
    assert cb.put(f"/goals/{g['id']}/tasks/{mine['id']}").status_code == 404
    other_goal = goal(cb)
    assert cb.put(f"/goals/{other_goal['id']}/tasks/{t['id']}").status_code == 404  # not their task


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    assert client.get("/goals").status_code in (401, 403)
    assert client.post("/goals", json={}).status_code in (401, 403)

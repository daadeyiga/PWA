import uuid
from datetime import datetime, timedelta, timezone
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


AMS = ZoneInfo("Europe/Amsterdam")


def cat(client, name="Business") -> str:
    return next(c["id"] for c in client.get("/categories").json() if c["name"] == name)


def today():
    return datetime.now(AMS).date()


def mk(client, title="Write report", **extra) -> dict:
    r = client.post("/tasks", json={"title": title, "category_id": extra.pop("category_id", None) or cat(client), **extra})
    assert r.status_code == 201, r.text
    return r.json()


def sql(dburl, query, params=()):
    with psycopg.connect(dburl, autocommit=True) as c:
        return c.execute(query, params).fetchall() if query.lstrip().lower().startswith("select") else c.execute(query, params)


def session(dburl, uid, task_id, day, start, end):
    """A finished work session on local `day` from "HH:MM" to "HH:MM" (end may be on the next day: "+1 01:00")."""
    def at(d, hm):
        add = 0
        if hm.startswith("+1 "):
            add, hm = 1, hm[3:]
        return f"{d + timedelta(days=add)} {hm}"
    with psycopg.connect(dburl, autocommit=True) as c:
        cat_id = c.execute("select category_id from tasks where id = %s", (task_id,)).fetchone()[0]
        c.execute(
            "insert into task_sessions (user_id, task_id, category_id, started_at, ended_at) values "
            "(%s, %s, %s, (%s::timestamp at time zone 'Europe/Amsterdam'), (%s::timestamp at time zone 'Europe/Amsterdam'))",
            (uid, task_id, cat_id, at(day, start), at(day, end)),
        )


def block(dburl, uid, task_id, day, start, end):
    with psycopg.connect(dburl, autocommit=True) as c:
        c.execute(
            "insert into task_schedules (user_id, task_id, start_at, end_at, original_start_at, original_end_at) values "
            "(%s, %s, (%s::timestamp at time zone 'Europe/Amsterdam'), (%s::timestamp at time zone 'Europe/Amsterdam'), "
            "(%s::timestamp at time zone 'Europe/Amsterdam'), (%s::timestamp at time zone 'Europe/Amsterdam'))",
            (uid, task_id, f"{day} {start}", f"{day} {end}", f"{day} {start}", f"{day} {end}"),
        )


def finish(dburl, task_id, day, at="15:00"):
    sql(dburl, "update tasks set status = 'completed', completed_at = (%s::timestamp at time zone 'Europe/Amsterdam') where id = %s", (f"{day} {at}", task_id))


def generate(c, day, expect=200):
    r = c.post(f"/reviews/{day}/generate")
    assert r.status_code == expect, r.text
    return r.json()


D = lambda n=2: today() - timedelta(days=n)  # noqa: E731


def test_empty_day_has_no_score(me):
    _, c = me
    r = generate(c, D())
    assert r["score"] is None
    assert r["tasks_total"] == 0 and r["work_minutes"] == 0
    assert "No work time was tracked." in r["observations"]
    assert r["provisional"] is False  # a past day with no timer is final
    assert all(v["points"] is None for v in r["score_breakdown"].values())


def test_score_from_tasks_time_and_plan(me, dburl):
    uid, c = me
    d = D()
    a = mk(c, "a", due_date=str(d))
    b = mk(c, "b", due_date=str(d))
    finish(dburl, a["id"], d)  # one of two done
    session(dburl, uid, a["id"], d, "09:00", "12:00")  # 3 h worked of a 6 h goal
    block(dburl, uid, a["id"], d, "09:00", "13:00")  # 4 h planned
    r = generate(c, d)
    # tasks .5 (30), time .5 (20), plan 180/240 = .75 (20). Habits and goals do not apply.
    # (15 + 10 + 15) / 70 * 100
    assert r["score"] == 57.14
    assert r["tasks_total"] == 2 and r["tasks_completed"] == 1
    assert r["work_minutes"] == 180 and r["planned_minutes"] == 240
    bd = r["score_breakdown"]
    assert bd["task_completion"]["value"] == 0.5 and bd["planned_vs_actual"]["value"] == 0.75
    assert bd["habit_completion"]["points"] is None
    # each part is rounded on its own, so the parts can be a cent off the rounded total
    assert abs(sum(x["points"] for x in bd.values() if x["points"] is not None) - r["score"]) <= 0.02
    assert r["weights_used"]["task_completion"] == 30 and r["formula_version"] == 1
    assert any("1 of 2 tasks" in o or "1 of 2" in o for o in r["observations"])
    assert any("Business" in o for o in r["observations"])


def test_tasks_finished_early_still_count_for_their_due_day(me, dburl):
    _, c = me
    d = D()
    t = mk(c, due_date=str(d))
    finish(dburl, t["id"], d - timedelta(days=1))  # done the day before it was due
    r = generate(c, d)
    assert r["tasks_total"] == 1 and r["tasks_completed"] == 1


def test_cancelled_and_deleted_tasks_are_ignored(me):
    _, c = me
    d = D()
    x, y = mk(c, "x", due_date=str(d)), mk(c, "y", due_date=str(d))
    c.post(f"/tasks/{x['id']}/cancel")
    c.delete(f"/tasks/{y['id']}")
    assert generate(c, d)["tasks_total"] == 0


def test_working_more_than_planned_is_not_punished(me, dburl):
    uid, c = me
    d = D()
    t = mk(c)
    session(dburl, uid, t["id"], d, "09:00", "13:00")  # 4 h
    block(dburl, uid, t["id"], d, "09:00", "10:00")  # 1 h planned
    r = generate(c, d)
    assert r["score_breakdown"]["planned_vs_actual"]["value"] == 1.0


def test_work_over_midnight_is_split(me, dburl):
    uid, c = me
    d = D(3)
    t = mk(c)
    session(dburl, uid, t["id"], d, "23:00", "+1 01:00")
    assert generate(c, d)["work_minutes"] == 60
    assert generate(c, d + timedelta(days=1))["work_minutes"] == 60


def test_habits_count_when_due(me, dburl):
    _, c = me
    d = D()
    h = c.post("/habits", json={"name": "Read"}).json()
    sql(dburl, "update habits set created_at = now() - interval '10 days' where id = %s", (h["id"],))
    r = generate(c, d)
    assert r["score"] == 0.0 and r["score_breakdown"]["habit_completion"]["value"] == 0.0  # due and missed
    c.put(f"/habits/{h['id']}/logs/{d}")
    r = generate(c, d)
    # habits 15 of 35: time worked (0 of the goal) still counts once anything else applies
    assert r["score"] == 42.86 and r["score_breakdown"]["habit_completion"]["value"] == 1.0
    assert any("Habits: 1 of 1" in o for o in r["observations"])


def test_skipped_habit_is_not_due(me, dburl):
    _, c = me
    d = D()
    h = c.post("/habits", json={"name": "Read"}).json()
    sql(dburl, "update habits set created_at = now() - interval '10 days' where id = %s", (h["id"],))
    c.put(f"/habits/{h['id']}/logs/{d}", json={"status": "skipped"})
    assert generate(c, d)["score"] is None


def test_goal_pace(me, dburl):
    uid, c = me
    d = D()
    t = mk(c)
    session(dburl, uid, t["id"], d, "10:00", "12:30")  # 2.5 h
    start, end = d - timedelta(days=4), d + timedelta(days=5)  # a 10 day goal, day 5 of 10 is d
    g = c.post("/goals", json={"title": "10 hours", "metric_type": "hours_logged", "target_value": 10, "start_date": str(start), "end_date": str(end)})
    assert g.status_code == 201
    r = generate(c, d)
    # expected by day 5: 5 h; achieved 2.5 h -> .5. Time: 150/360. (20 * .41667 + 15 * .5) / 35
    assert r["score_breakdown"]["goal_progress"]["value"] == 0.5
    assert r["score"] == 45.24


def test_goal_measured_only_up_to_the_day(me, dburl):
    uid, c = me
    d = D(3)
    t = mk(c)
    session(dburl, uid, t["id"], d, "10:00", "12:00")  # 2 h on d
    session(dburl, uid, t["id"], d + timedelta(days=1), "10:00", "18:00")  # 8 h the day after
    c.post("/goals", json={"title": "g", "metric_type": "hours_logged", "target_value": 10, "start_date": str(d), "end_date": str(d + timedelta(days=9))})
    r = generate(c, d)
    assert r["score_breakdown"]["goal_progress"]["value"] == 1.0  # expected 1 h by day one, had 2


def test_custom_weights(me, dburl):
    uid, c = me
    d = D()
    t = mk(c, due_date=str(d))
    session(dburl, uid, t["id"], d, "09:00", "12:00")
    sql(dburl, "update user_preferences set score_weights = %s::jsonb where user_id = %s",
        ('{"task_completion":100,"time_utilisation":0,"planned_vs_actual":0,"habit_completion":0,"goal_progress":0}', uid))
    r = generate(c, d)
    assert r["score"] == 0.0 and r["weights_used"]["task_completion"] == 100  # the task is not done
    sql(dburl, "update user_preferences set score_weights = '{\"task_completion\": -3}'::jsonb where user_id = %s", (uid,))
    assert generate(c, d)["weights_used"]["task_completion"] == 30  # nonsense falls back to the defaults


def test_daily_goal_minutes_setting(me, dburl):
    uid, c = me
    d = D()
    t = mk(c)
    session(dburl, uid, t["id"], d, "09:00", "10:00")
    sql(dburl, "update user_preferences set daily_work_goal_minutes = 120 where user_id = %s", (uid,))
    assert generate(c, d)["score_breakdown"]["time_utilisation"]["value"] == 0.5


def test_today_is_provisional_until_the_end_of_day(me, dburl):
    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '23:59:59' where user_id = %s", (uid,))
    r = generate(c, today())
    assert r["provisional"] is True
    assert any("not over yet" in o for o in r["observations"])
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    assert generate(c, today())["provisional"] is False


def test_a_running_timer_makes_the_review_provisional(me, dburl):
    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    t = mk(c)
    assert c.post("/tracking/start", json={"task_id": t["id"]}).status_code == 200
    r = generate(c, today())
    assert r["provisional"] is True and any("timer was still running" in o for o in r["observations"])
    assert generate(c, D())["provisional"] is False  # an earlier day is unaffected


def test_regenerating_keeps_the_reflection(me):
    _, c = me
    d = D()
    generate(c, d)
    r = c.put(f"/reviews/{d}/reflection", json={"reflection": "  Good focus.  "}).json()
    assert r["reflection"] == "Good focus."
    assert generate(c, d)["reflection"] == "Good focus."
    assert c.put(f"/reviews/{d}/reflection", json={"reflection": "   "}).json()["reflection"] is None
    assert c.put(f"/reviews/{d}/reflection", json={"reflection": "x" * 5001}).status_code == 422
    assert c.put(f"/reviews/{D(5)}/reflection", json={"reflection": "x"}).status_code == 404  # no review yet


def test_live_preview_saves_nothing(me):
    _, c = me
    d = D()
    assert c.get(f"/reviews/{d}/live").status_code == 200
    assert c.get(f"/reviews/{d}").status_code == 404
    generate(c, d)
    assert c.get(f"/reviews/{d}").status_code == 200


def test_future_days_are_refused(me):
    _, c = me
    tomorrow = today() + timedelta(days=1)
    assert c.post(f"/reviews/{tomorrow}/generate").status_code == 422
    assert c.get(f"/reviews/{tomorrow}/live").status_code == 422


def test_list_reviews(me):
    _, c = me
    for n in (4, 3, 2):
        generate(c, D(n))
    rows = c.get(f"/reviews?from={D(4)}&to={D(2)}").json()
    assert [r["review_date"] for r in rows] == [str(D(2)), str(D(3)), str(D(4))]  # newest first
    assert c.get(f"/reviews?from={D(3)}&to={D(3)}").json()[0]["review_date"] == str(D(3))
    assert c.get(f"/reviews?from={D(2)}&to={D(4)}").status_code == 422
    assert c.get("/reviews?from=2024-01-01&to=2026-01-01").status_code == 422


def test_reviews_are_private(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    generate(ca, D())
    cb = client_for(b)
    assert cb.get(f"/reviews/{D()}").status_code == 404
    assert cb.get(f"/reviews?from={D(5)}&to={today()}").json() == []
    assert cb.put(f"/reviews/{D()}/reflection", json={"reflection": "mine now"}).status_code == 404
    generate(cb, D())  # their own copy for the same day does not touch mine
    assert client_for(a).get(f"/reviews/{D()}").json()["reflection"] is None


# ---------- analytics ----------


def test_analytics_summary(me, dburl):
    uid, c = me
    d1, d2 = D(3), D(2)
    biz, personal = mk(c, "biz"), mk(c, "personal", category_id=cat(c, "Personal"))
    session(dburl, uid, biz["id"], d1, "09:00", "11:00")  # 2 h
    session(dburl, uid, biz["id"], d1, "23:00", "+1 01:00")  # 1 h on d1, 1 h on d2
    session(dburl, uid, personal["id"], d2, "10:00", "10:30")  # 30 min
    block(dburl, uid, biz["id"], d1, "14:00", "16:00")
    finish(dburl, biz["id"], d2, "12:00")
    r1, r2 = generate(c, d1), generate(c, d2)
    s = c.get(f"/analytics/summary?from={d1 - timedelta(days=1)}&to={d2 + timedelta(days=1)}").json()
    days = {x["date"]: x for x in s["days"]}
    assert len(s["days"]) == 4 and s["days"][0]["work_minutes"] == 0
    assert days[str(d1)]["work_minutes"] == 180 and days[str(d2)]["work_minutes"] == 90
    assert days[str(d1)]["planned_minutes"] == 120
    assert days[str(d2)]["tasks_completed"] == 1 and days[str(d1)]["tasks_completed"] == 0
    assert days[str(d1)]["score"] == r1["score"] and days[str(d2)]["score"] == r2["score"]
    assert [(x["name"], x["minutes"]) for x in s["categories"]] == [("Business", 240), ("Personal", 30)]
    t = s["totals"]
    assert t["work_minutes"] == 270 and t["active_days"] == 2 and t["avg_work_minutes_per_active_day"] == 135
    assert t["tasks_completed"] == 1 and t["planned_minutes"] == 120
    scores = [x for x in (r1["score"], r2["score"]) if x is not None]
    assert t["avg_score"] == (round(sum(scores) / len(scores), 1) if scores else None)
    assert (t["best_day"] is None) == (not scores)


def test_analytics_empty_and_rules(me):
    _, c = me
    s = c.get(f"/analytics/summary?from={D(2)}&to={D(0)}").json()
    assert len(s["days"]) == 3 and s["categories"] == []
    assert s["totals"] == {"work_minutes": 0, "planned_minutes": 0, "tasks_completed": 0, "active_days": 0,
                           "avg_work_minutes_per_active_day": 0, "avg_score": None, "best_day": None}
    assert c.get(f"/analytics/summary?from={D(0)}&to={D(2)}").status_code == 422
    assert c.get("/analytics/summary?from=2024-01-01&to=2026-01-01").status_code == 422


def test_analytics_is_private(make_user, client_for, dburl):
    a, b = make_user(), make_user()
    ca = client_for(a)
    t = mk(ca)
    session(dburl, a, t["id"], D(), "09:00", "10:00")
    cb = client_for(b)
    s = cb.get(f"/analytics/summary?from={D(2)}&to={D(0)}").json()
    assert s["totals"]["work_minutes"] == 0 and s["categories"] == []


# ---------- the nightly job ----------


def test_job_writes_reviews_and_leaves_final_ones_alone(me, dburl, engine):
    from app.services import reviews as svc

    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    svc.run_daily_job(engine)
    mine = lambda: {r["review_date"]: r for r in c.get(f"/reviews?from={D(1)}&to={today()}").json()}  # noqa: E731
    first = mine()
    assert set(first) == {str(D(1)), str(today())}
    assert all(not r["provisional"] for r in first.values())
    svc.run_daily_job(engine)
    again = mine()
    assert {k: v["generated_at"] for k, v in first.items()} == {k: v["generated_at"] for k, v in again.items()}  # untouched


def test_job_waits_for_the_end_of_day(me, dburl, engine):
    from app.services import reviews as svc

    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '23:59:59' where user_id = %s", (uid,))
    svc.run_daily_job(engine, now=datetime.now(timezone.utc).replace(hour=0, minute=1, second=0))  # early morning UTC
    got = c.get(f"/reviews?from={D(1)}&to={today()}").json()
    assert str(today()) not in [r["review_date"] for r in got]


def test_job_redoes_provisional_reviews(me, dburl, engine):
    from app.services import reviews as svc

    uid, c = me
    sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (uid,))
    t = mk(c)
    c.post("/tracking/start", json={"task_id": t["id"]})  # a timer keeps today provisional
    svc.run_daily_job(engine)
    first = c.get(f"/reviews/{today()}").json()
    assert first["provisional"] is True
    svc.run_daily_job(engine)
    assert c.get(f"/reviews/{today()}").json()["generated_at"] > first["generated_at"]
    c.post("/tracking/stop", json={"complete": False})
    svc.run_daily_job(engine)
    assert c.get(f"/reviews/{today()}").json()["provisional"] is False


def test_one_users_failure_does_not_stop_the_others(make_user, client_for, dburl, engine, monkeypatch):
    from app.services import reviews as svc

    bad, good = make_user(), make_user()
    for u in (bad, good):
        sql(dburl, "update user_preferences set end_of_day_time = '00:00:00' where user_id = %s", (u,))
    real = svc.generate

    def flaky(db, user_id, day):
        if str(user_id) == bad:
            raise RuntimeError("boom")
        return real(db, user_id, day)

    monkeypatch.setattr(svc, "generate", flaky)
    summary = svc.run_daily_job(engine)
    assert summary["failed"] >= 1
    assert client_for(good).get(f"/reviews/{today()}").status_code == 200
    assert client_for(bad).get(f"/reviews/{today()}").status_code == 404


def test_job_endpoint_needs_the_secret(monkeypatch):
    import app.routers.internal as internal
    from app.core.config import get_settings

    monkeypatch.setattr(internal.reviews, "run_daily_job", lambda engine: {"users": 0, "generated": 0, "failed": 0})
    monkeypatch.setattr(internal, "get_engine", lambda: None)
    app.dependency_overrides.clear()
    client = TestClient(app)
    try:
        monkeypatch.setenv("CRON_SECRET", "change-me")  # the placeholder must never work
        get_settings.cache_clear()
        assert client.post("/internal/jobs/daily-reviews", headers={"X-Cron-Secret": "change-me"}).status_code == 503
        monkeypatch.setenv("CRON_SECRET", "s3cret-value")
        get_settings.cache_clear()
        assert client.post("/internal/jobs/daily-reviews").status_code == 403
        assert client.post("/internal/jobs/daily-reviews", headers={"X-Cron-Secret": "nope"}).status_code == 403
        ok = client.post("/internal/jobs/daily-reviews", headers={"X-Cron-Secret": "s3cret-value"})
        assert ok.status_code == 200 and ok.json()["failed"] == 0
        assert "/internal/jobs/daily-reviews" not in client.get("/openapi.json").text  # not advertised
    finally:
        get_settings.cache_clear()


def test_login_required():
    app.dependency_overrides.clear()
    client = TestClient(app)
    for path in (f"/reviews/{today()}", f"/reviews?from={D(3)}&to={D(1)}", f"/analytics/summary?from={D(3)}&to={D(1)}"):
        assert client.get(path).status_code in (401, 403)
    assert client.post(f"/reviews/{today()}/generate").status_code in (401, 403)


def test_summary_days_carry_the_task_total_once_reviewed(me):
    _, c = me
    mk(c, "Planned today", due_date=str(today()))
    days = lambda: {d["date"]: d for d in c.get(f"/analytics/summary?from={D(1)}&to={today()}").json()["days"]}  # noqa: E731
    assert days()[str(today())]["tasks_total"] is None  # no saved review yet
    c.post(f"/reviews/{today()}/generate")
    got = days()
    assert got[str(today())]["tasks_total"] == c.get(f"/reviews/{today()}").json()["tasks_total"] >= 1
    assert got[str(D(1))]["tasks_total"] is None  # that day was never reviewed

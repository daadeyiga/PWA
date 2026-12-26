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


def test_settings_defaults_and_patch(me):
    _, c = me
    s = c.get("/settings").json()
    assert s["timezone"] == "Europe/Amsterdam" and s["week_starts_on"] == 1
    assert s["end_of_day_time"] == "22:00:00" and s["daily_work_goal_minutes"] == 360
    assert sum(s["score_weights"].values()) == 100
    assert all(s["notification_settings"].values())  # nothing is switched off yet

    r = c.patch("/settings", json={"timezone": "Asia/Tokyo", "week_starts_on": 0, "end_of_day_time": "21:30", "theme": "dark", "display_name": "  Dami "})
    assert r.status_code == 200, r.text
    s = r.json()
    assert (s["timezone"], s["week_starts_on"], s["theme"], s["display_name"]) == ("Asia/Tokyo", 0, "dark", "Dami")
    assert s["end_of_day_time"] == "21:30:00"
    assert c.get("/settings").json()["timezone"] == "Asia/Tokyo"  # saved, not just echoed


def test_settings_validation(me):
    _, c = me
    bad = [
        {"timezone": "Mars/Olympus"},
        {"timezone": ""},
        {"week_starts_on": 2},
        {"theme": "blue"},
        {"daily_work_goal_minutes": 0},
        {"daily_work_goal_minutes": 5000},
        {"end_of_day_time": "25:00"},
        {"score_weights": {"task_completion": 50, "time_utilisation": 20, "planned_vs_actual": 20, "habit_completion": 15, "goal_progress": 15}},  # 120
        {"score_weights": {"task_completion": 100}},  # missing parts
        {"score_weights": {"task_completion": -10, "time_utilisation": 50, "planned_vs_actual": 20, "habit_completion": 20, "goal_progress": 20}},
        {"notification_settings": {"spam": True}},
    ]
    for body in bad:
        assert c.patch("/settings", json=body).status_code == 422, body
    assert c.get("/settings").json()["timezone"] == "Europe/Amsterdam"  # nothing half-applied


def test_weights_save_and_drive_the_next_score(me):
    _, c = me
    w = {"task_completion": 100, "time_utilisation": 0, "planned_vs_actual": 0, "habit_completion": 0, "goal_progress": 0}
    assert c.patch("/settings", json={"score_weights": w}).status_code == 200
    assert c.get("/settings").json()["score_weights"]["task_completion"] == 100
    live = c.get(f"/reviews/{date.today().isoformat()}/live").json()
    assert live["weights_used"]["task_completion"] == 100


def test_notification_switches_merge(me):
    _, c = me
    c.patch("/settings", json={"notification_settings": {"overdue_tasks": False}})
    c.patch("/settings", json={"notification_settings": {"long_timer": False}})
    n = c.get("/settings").json()["notification_settings"]
    assert n["overdue_tasks"] is False and n["long_timer"] is False and n["review_ready"] is True


def test_reset_keeps_name_and_switches(me):
    _, c = me
    c.patch("/settings", json={"display_name": "Dami", "theme": "dark", "timezone": "Asia/Tokyo", "notification_settings": {"review_ready": False}})
    s = c.post("/settings/reset").json()
    assert (s["timezone"], s["theme"], s["end_of_day_time"]) == ("Europe/Amsterdam", "light", "22:00:00")
    assert s["display_name"] == "Dami" and s["notification_settings"]["review_ready"] is False


def test_settings_are_private(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    ca.patch("/settings", json={"theme": "dark", "display_name": "A"})
    cb = client_for(b)
    s = cb.get("/settings").json()
    assert s["theme"] == "light" and s["display_name"] is None


def test_journal_upsert_get_delete(me):
    _, c = me
    day = (date.today() - timedelta(days=1)).isoformat()
    assert c.get(f"/journal/{day}").status_code == 404
    r = c.put(f"/journal/{day}", json={"mood": 4, "achievements": " Shipped it ", "challenges": "", "notes": None})
    assert r.status_code == 200, r.text
    e = r.json()
    assert e["mood"] == 4 and e["achievements"] == "Shipped it" and e["challenges"] is None
    created = e["created_at"]
    r2 = c.put(f"/journal/{day}", json={"mood": 2, "notes": "Rough"})  # second save replaces the first
    assert r2.json()["mood"] == 2 and r2.json()["achievements"] is None and r2.json()["created_at"] == created
    assert len(c.get("/journal").json()) == 1  # still one entry for the day
    assert c.delete(f"/journal/{day}").status_code == 204
    assert c.delete(f"/journal/{day}").status_code == 404


def test_journal_validation(me):
    _, c = me
    today = date.today().isoformat()
    assert c.put(f"/journal/{today}", json={}).status_code == 422  # empty
    assert c.put(f"/journal/{today}", json={"notes": "  "}).status_code == 422
    assert c.put(f"/journal/{today}", json={"mood": 6}).status_code == 422
    assert c.put(f"/journal/{today}", json={"mood": 0}).status_code == 422
    assert c.put(f"/journal/{today}", json={"notes": "x" * 5001}).status_code == 422
    tomorrow = (date.today() + timedelta(days=3)).isoformat()
    assert c.put(f"/journal/{tomorrow}", json={"mood": 3}).status_code == 422


def test_journal_list_range_search_and_private(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    d = [(date.today() - timedelta(days=i)).isoformat() for i in (1, 2, 3)]
    ca.put(f"/journal/{d[0]}", json={"notes": "Went for a run"})
    ca.put(f"/journal/{d[1]}", json={"achievements": "Finished 100% of the notes_final"})
    ca.put(f"/journal/{d[2]}", json={"challenges": "Late start"})
    assert [e["entry_date"] for e in ca.get("/journal").json()] == d  # newest first
    assert [e["entry_date"] for e in ca.get("/journal", params={"from": d[1], "to": d[1]}).json()] == [d[1]]
    assert [e["entry_date"] for e in ca.get("/journal", params={"q": "RUN"}).json()] == [d[0]]
    assert [e["entry_date"] for e in ca.get("/journal", params={"q": "100%"}).json()] == [d[1]]
    assert ca.get("/journal", params={"q": "%"}).json() == [ca.get(f"/journal/{d[1]}").json()]  # a % is searched for, not a wildcard
    assert ca.get("/journal", params={"q": "_"}).json() == [ca.get(f"/journal/{d[1]}").json()]
    cb = client_for(b)
    assert cb.get("/journal").json() == []
    assert cb.get(f"/journal/{d[0]}").status_code == 404
    assert cb.delete(f"/journal/{d[0]}").status_code == 404

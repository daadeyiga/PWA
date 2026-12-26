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


def mk(client, title="Write report") -> dict:
    return client.post("/tasks", json={"title": title, "category_id": cat(client)}).json()


def test_activity_feed_newest_first_limited_and_private(make_user, client_for):
    a, b = make_user(), make_user()
    ca = client_for(a)
    t = mk(ca, "Feed me")
    ca.post("/tracking/start", json={"task_id": t["id"]})
    ca.post("/tracking/pause")
    ca.post("/tracking/stop", json={"complete": True})
    feed = ca.get("/activity").json()
    kinds = [e["event_type"] for e in feed]
    assert kinds[0] == "completed" and "started" in kinds and "paused" in kinds
    assert all(e["task_title"] == "Feed me" for e in feed)
    assert len(ca.get("/activity", params={"limit": 2}).json()) == 2
    assert ca.get("/activity", params={"limit": 0}).status_code == 422
    cb = client_for(b)
    assert cb.get("/activity").json() == []


def test_activity_hides_deleted_tasks(me):
    _, c = me
    t = mk(c, "Gone")
    c.delete(f"/tasks/{t['id']}")
    assert c.get("/activity").json() == []

import uuid

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from app.core.security import AuthUser, get_current_user
from app.db.session import get_db, make_session
from app.main import app
from tests.conftest import ADMIN_URL

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")

DEFAULTS = {"Education", "Business", "Personal", "Health and Fitness", "Leisure", "Other"}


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
    """A test client that acts as the given user, going through real row level security."""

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


def names(response) -> set[str]:
    return {c["name"] for c in response.json()}


def by_name(client, name: str) -> dict:
    return next(c for c in client.get("/categories?include_archived=true").json() if c["name"] == name)


def add_task(dburl, uid: str, category_id: str, status: str = "todo") -> None:
    completed = "now()" if status == "completed" else "null"
    with psycopg.connect(dburl, autocommit=True) as c:
        c.execute(
            f"insert into tasks (user_id, category_id, title, status, completed_at) "
            f"values (%s, %s, 'T', %s, {completed})",
            (uid, category_id, status),
        )


def test_new_user_starts_with_the_six_default_categories(me):
    _, client = me
    assert names(client.get("/categories")) == DEFAULTS


def test_create_a_category(me):
    _, client = me
    r = client.post("/categories", json={"name": "  Side project  ", "color": "#0E9AA7", "icon": "code"})
    assert r.status_code == 201
    assert r.json()["name"] == "Side project"
    assert "Side project" in names(client.get("/categories"))


def test_duplicate_name_is_rejected_ignoring_case(me):
    _, client = me
    assert client.post("/categories", json={"name": "education"}).status_code == 409


def test_bad_input_is_rejected(me):
    _, client = me
    assert client.post("/categories", json={"name": "X", "color": "blue"}).status_code == 422
    assert client.post("/categories", json={"name": "   "}).status_code == 422
    assert client.post("/categories", json={"name": "x" * 61}).status_code == 422


def test_rename_and_recolour(me):
    _, client = me
    cat = by_name(client, "Leisure")
    r = client.patch(f"/categories/{cat['id']}", json={"name": "Fun", "color": "#123456"})
    assert r.status_code == 200
    assert (r.json()["name"], r.json()["color"]) == ("Fun", "#123456")
    # renaming to another existing name is refused, keeping its own name is fine
    assert client.patch(f"/categories/{cat['id']}", json={"name": "Business"}).status_code == 409
    assert client.patch(f"/categories/{cat['id']}", json={"name": "Fun"}).status_code == 200


def test_archive_an_unused_category_and_restore_it(me):
    _, client = me
    cat = by_name(client, "Leisure")
    assert client.post(f"/categories/{cat['id']}/archive").status_code == 200
    assert "Leisure" not in names(client.get("/categories"))
    assert "Leisure" in names(client.get("/categories?include_archived=true"))
    assert client.post(f"/categories/{cat['id']}/restore").json()["archived_at"] is None
    assert "Leisure" in names(client.get("/categories"))


def test_archiving_a_category_with_open_tasks_needs_somewhere_to_move_them(me, dburl):
    uid, client = me
    edu, other = by_name(client, "Education"), by_name(client, "Other")
    add_task(dburl, uid, edu["id"], "todo")
    add_task(dburl, uid, edu["id"], "completed")

    refused = client.post(f"/categories/{edu['id']}/archive")
    assert refused.status_code == 409
    assert "1 open tasks" in refused.json()["detail"]
    assert by_name(client, "Education")["archived_at"] is None

    assert client.post(f"/categories/{edu['id']}/archive", json={"reassign_to": other["id"]}).status_code == 200
    assert by_name(client, "Other")["open_tasks"] == 1
    # finished work keeps the category it was done under, so history does not change
    with psycopg.connect(dburl, autocommit=True) as c:
        done = c.execute(
            "select category_id from tasks where user_id=%s and status='completed'", (uid,)
        ).fetchone()[0]
    assert str(done) == edu["id"]


def test_cannot_move_tasks_to_itself_or_to_an_archived_category(me, dburl):
    uid, client = me
    edu, leisure = by_name(client, "Education"), by_name(client, "Leisure")
    add_task(dburl, uid, edu["id"])
    client.post(f"/categories/{leisure['id']}/archive")
    assert client.post(f"/categories/{edu['id']}/archive", json={"reassign_to": edu["id"]}).status_code == 400
    assert client.post(f"/categories/{edu['id']}/archive", json={"reassign_to": leisure["id"]}).status_code == 400


def test_cannot_archive_the_last_active_category(me):
    _, client = me
    active = client.get("/categories").json()
    for cat in active[:-1]:
        assert client.post(f"/categories/{cat['id']}/archive").status_code == 200
    last = active[-1]
    r = client.post(f"/categories/{last['id']}/archive")
    assert r.status_code == 409


def test_open_task_counts_ignore_finished_and_deleted_tasks(me, dburl):
    uid, client = me
    cat = by_name(client, "Business")
    add_task(dburl, uid, cat["id"], "todo")
    add_task(dburl, uid, cat["id"], "in_progress")
    add_task(dburl, uid, cat["id"], "completed")
    with psycopg.connect(dburl, autocommit=True) as c:
        c.execute(
            "insert into tasks (user_id, category_id, title, deleted_at) values (%s, %s, 'gone', now())",
            (uid, cat["id"]),
        )
    assert by_name(client, "Business")["open_tasks"] == 2


def test_users_cannot_see_or_change_each_others_categories(make_user, client_for):
    a, b = make_user(), make_user()
    client_a, client_b = client_for(a), None
    cat_a = by_name(client_a, "Education")
    client_b = client_for(b)
    assert client_b.patch(f"/categories/{cat_a['id']}", json={"name": "Hacked"}).status_code == 404
    assert client_b.post(f"/categories/{cat_a['id']}/archive").status_code == 404
    assert client_b.post(f"/categories/{cat_a['id']}/restore").status_code == 404
    assert by_name(client_for(a), "Education")["archived_at"] is None
    # and each has their own set, so the same names are fine for both
    assert names(client_b.get("/categories")) == DEFAULTS


def test_unknown_category_is_404(me):
    _, client = me
    assert client.patch(f"/categories/{uuid.uuid4()}", json={"name": "x"}).status_code == 404


def test_requires_login():
    app.dependency_overrides.clear()
    assert TestClient(app).get("/categories").status_code == 401

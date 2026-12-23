import uuid

import psycopg
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.db.session import apply_rls_context
from tests.conftest import ADMIN_URL

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")


@pytest.fixture
def two_users(dburl):
    ids = []
    with psycopg.connect(dburl, autocommit=True) as c:
        for _ in range(2):
            uid = c.execute(
                "insert into auth.users (email) values (%s) returning id",
                (f"{uuid.uuid4().hex}@example.com",),
            ).fetchone()[0]
            c.execute("insert into categories (user_id, name) values (%s, 'Mine')", (uid,))
            ids.append(str(uid))
    return ids


@pytest.fixture
def engine(dburl):
    # one shared connection, so we can prove nothing leaks to the next request
    eng = create_engine(
        "postgresql+psycopg://",
        poolclass=StaticPool,
        creator=lambda: psycopg.connect(dburl),
    )
    yield eng
    eng.dispose()


def test_user_only_sees_own_rows(engine, two_users):
    a, b = two_users
    with Session(engine) as s, s.begin():
        apply_rls_context(s, a)
        owners = {str(r[0]) for r in s.execute(text("select user_id from categories"))}
    assert owners == {a}


def test_user_cannot_write_rows_for_someone_else(engine, two_users):
    a, b = two_users
    with pytest.raises(Exception, match="row-level security"):
        with Session(engine) as s, s.begin():
            apply_rls_context(s, a)
            s.execute(
                text("insert into categories (user_id, name) values (:u, 'Sneaky')"), {"u": b}
            )


def test_nothing_leaks_to_the_next_request_on_the_same_connection(engine, two_users):
    a, b = two_users
    with Session(engine) as s, s.begin():
        apply_rls_context(s, a)
        assert s.execute(text("select current_user")).scalar() == "authenticated"
    # same pooled connection, new transaction, no context applied
    with Session(engine) as s, s.begin():
        assert s.execute(text("select current_user")).scalar() != "authenticated"
        assert s.execute(text("select auth.uid()")).scalar() is None


def test_junk_user_id_is_rejected(engine, two_users):
    with Session(engine) as s, s.begin():
        with pytest.raises(ValueError):
            apply_rls_context(s, "1'; drop table tasks; --")


def test_row_level_security_still_applies_after_a_mid_request_commit(engine, two_users):
    from app.db.session import make_session

    a, b = two_users
    s = make_session(engine, a)
    try:
        assert s.execute(text("select current_user")).scalar() == "authenticated"
        s.commit()  # an endpoint committing part way through its work
        assert s.execute(text("select current_user")).scalar() == "authenticated"
        owners = {str(r[0]) for r in s.execute(text("select user_id from categories"))}
        assert owners == {a}
    finally:
        s.close()

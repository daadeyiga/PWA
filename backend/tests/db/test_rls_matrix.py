"""Row level security, every table, every operation, both roles.

Two users each have data in all 17 tables. For each table we check what the
`authenticated` role (a signed-in user) and the `anon` role (not signed in,
the public Supabase API) can do to the other user's rows.
"""
import uuid

import psycopg
import pytest

from tests.db.conftest import ADMIN_URL, USER_TABLES, owner_column, seed_full

pytestmark = pytest.mark.skipif(not ADMIN_URL, reason="TEST_DATABASE_ADMIN_URL not set")


@pytest.fixture(scope="module")
def seeded(dburl):
    with psycopg.connect(dburl, autocommit=True) as c:
        a = seed_full(c, f"{uuid.uuid4().hex}@x.com")
        b = seed_full(c, f"{uuid.uuid4().hex}@x.com")
    return dburl, a, b


@pytest.fixture
def conn(seeded):
    c = psycopg.connect(seeded[0])
    yield c
    c.rollback()
    c.close()


def act_as(conn, role, uid=None):
    conn.execute(f"set local role {role}")
    if uid:
        conn.execute("select set_config('request.jwt.claim.sub', %s, true)", (str(uid),))


def total(seeded, table, uid):
    with psycopg.connect(seeded[0], autocommit=True) as c:
        return c.execute(f"select count(*) from {table} where {owner_column(table)} = %s", (uid,)).fetchone()[0]


def test_seed_really_has_data_in_every_table(seeded):
    _, a, b = seeded
    for table in USER_TABLES:
        assert total(seeded, table, a) >= 1, table
        assert total(seeded, table, b) >= 1, table


@pytest.mark.parametrize("table", USER_TABLES)
def test_user_cannot_see_update_or_delete_another_users_rows(seeded, conn, table):
    _, a, b = seeded
    col = owner_column(table)
    before = total(seeded, table, b)
    act_as(conn, "authenticated", a)
    assert conn.execute(f"select count(*) from {table} where {col} = %s", (b,)).fetchone()[0] == 0
    assert conn.execute(f"update {table} set {col} = {col} where {col} = %s", (b,)).rowcount == 0
    assert conn.execute(f"delete from {table} where {col} = %s", (b,)).rowcount == 0
    conn.rollback()
    assert total(seeded, table, b) == before


@pytest.mark.parametrize("table", USER_TABLES)
def test_user_can_still_read_and_update_their_own_rows(seeded, conn, table):
    _, a, _ = seeded
    col = owner_column(table)
    own = total(seeded, table, a)
    act_as(conn, "authenticated", a)
    assert conn.execute(f"select count(*) from {table}").fetchone()[0] == own
    assert conn.execute(f"update {table} set {col} = {col}").rowcount == own


@pytest.mark.parametrize("table", USER_TABLES)
def test_user_cannot_hand_their_row_to_another_user(seeded, conn, table):
    _, a, b = seeded
    col = owner_column(table)
    act_as(conn, "authenticated", a)
    with pytest.raises(psycopg.Error):
        conn.execute(f"update {table} set {col} = %s", (b,))


@pytest.mark.parametrize("table", USER_TABLES)
def test_anon_can_do_nothing(seeded, conn, table):
    _, a, b = seeded
    col = owner_column(table)
    act_as(conn, "anon")
    assert conn.execute(f"select count(*) from {table}").fetchone()[0] == 0
    assert conn.execute(f"update {table} set {col} = {col}").rowcount == 0
    assert conn.execute(f"delete from {table}").rowcount == 0
    conn.rollback()
    assert total(seeded, table, a) >= 1 and total(seeded, table, b) >= 1


def test_anon_cannot_insert(seeded, conn):
    _, a, _ = seeded
    act_as(conn, "anon")
    with pytest.raises(psycopg.Error):
        conn.execute("insert into categories (user_id, name) values (%s, 'Sneaky')", (a,))


def test_signed_in_user_cannot_insert_for_someone_else(seeded, conn):
    _, a, b = seeded
    act_as(conn, "authenticated", a)
    with pytest.raises(psycopg.Error):
        conn.execute("insert into categories (user_id, name) values (%s, 'Sneaky')", (b,))


def test_a_request_with_no_user_sees_nothing_even_when_role_is_authenticated(seeded, conn):
    act_as(conn, "authenticated")  # role set, but no user id in the claims
    for table in USER_TABLES:
        assert conn.execute(f"select count(*) from {table}").fetchone()[0] == 0, table

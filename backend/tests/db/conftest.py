import os
import uuid
from pathlib import Path

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

ADMIN_URL = os.environ.get("TEST_DATABASE_ADMIN_URL")
HERE = Path(__file__).parent
SCHEMA = HERE.parent.parent / "alembic" / "sql" / "0001_initial_schema.sql"


@pytest.fixture(scope="module")
def dburl():
    name = f"mp_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'create database "{name}"')
    url = make_conninfo(ADMIN_URL, dbname=name)
    with psycopg.connect(url, autocommit=True) as c:
        c.execute((HERE / "stub_auth.sql").read_text())
        c.execute(SCHEMA.read_text())
    yield url
    with psycopg.connect(ADMIN_URL, autocommit=True) as admin:
        admin.execute(f'drop database "{name}" with (force)')



import json
import uuid
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Depends
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import AuthUser, get_current_user


@lru_cache
def get_engine() -> Engine:
    # prepare_threshold=None keeps this safe behind Supabase's transaction pooler
    return create_engine(
        get_settings().database_url,
        pool_pre_ping=True,
        connect_args={"prepare_threshold": None},
    )


def apply_rls_context(executor, user_id: str) -> None:
    """Make Postgres treat this transaction as the signed-in user.

    `executor` is a Session or a Connection. Everything is transaction-local
    (set_config(..., true)), so nothing can leak to the next request that
    reuses this pooled connection. The user id comes from the verified token,
    never from the request body.
    """
    uid = str(uuid.UUID(user_id))  # raises on anything that is not a real uuid
    claims = json.dumps({"sub": uid, "role": "authenticated"})
    executor.execute(text("select set_config('request.jwt.claim.sub', :sub, true)"), {"sub": uid})
    executor.execute(text("select set_config('request.jwt.claims', :claims, true)"), {"claims": claims})
    executor.execute(text("select set_config('role', 'authenticated', true)"))


def make_session(engine: Engine, user_id: str) -> Session:
    """A session that runs as `user_id` in every transaction it starts.

    The context is re-applied each time a transaction begins, so an endpoint
    can commit part way through and the next statements still run under RLS.
    """
    uid = str(uuid.UUID(user_id))
    session = Session(engine, expire_on_commit=False)

    @event.listens_for(session, "after_begin")
    def _apply(_session, _transaction, connection):
        apply_rls_context(connection, uid)

    return session


def get_db(user: AuthUser = Depends(get_current_user)) -> Iterator[Session]:
    """One session per request, running as the signed-in user (RLS applies).

    Endpoints that write call db.commit() themselves. Anything not committed
    is rolled back when the request ends.
    """
    session = make_session(get_engine(), user.id)
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()

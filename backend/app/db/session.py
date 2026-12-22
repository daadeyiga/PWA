import json
import uuid
from collections.abc import Iterator
from functools import lru_cache

from fastapi import Depends
from sqlalchemy import create_engine, text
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


def apply_rls_context(session: Session, user_id: str) -> None:
    """Make Postgres treat this transaction as the signed-in user.

    Everything is transaction-local (set_config(..., true)), so nothing can
    leak to the next request that reuses this pooled connection. The user id
    comes from the verified token, never from the request body.
    """
    uid = str(uuid.UUID(user_id))  # raises on anything that is not a real uuid
    claims = json.dumps({"sub": uid, "role": "authenticated"})
    session.execute(text("select set_config('request.jwt.claim.sub', :sub, true)"), {"sub": uid})
    session.execute(text("select set_config('request.jwt.claims', :claims, true)"), {"claims": claims})
    session.execute(text("select set_config('role', 'authenticated', true)"))


def get_db(user: AuthUser = Depends(get_current_user)) -> Iterator[Session]:
    """One transaction per request, running as the signed-in user (RLS applies)."""
    with Session(get_engine()) as session, session.begin():
        apply_rls_context(session, user.id)
        yield session

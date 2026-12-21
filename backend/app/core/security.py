import logging
from dataclasses import dataclass
from functools import lru_cache

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jwt import PyJWKClient

from app.core.config import Settings, get_settings

logger = logging.getLogger("uvicorn.error")

bearer = HTTPBearer(auto_error=False)

ASYMMETRIC = ["ES256", "RS256", "EdDSA"]


@dataclass(frozen=True)
class AuthUser:
    id: str
    email: str | None


@lru_cache
def _jwks_client(jwks_url: str) -> PyJWKClient:
    # PyJWKClient caches the keys, so Supabase is not called on every request.
    return PyJWKClient(jwks_url, cache_keys=True)


def _unauthorized(detail: str = "Not authenticated") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def decode_token(token: str, settings: Settings) -> dict:
    """Verify a Supabase access token and return its claims.

    New Supabase projects sign with asymmetric keys (checked against the
    project's public keys). Older projects use a shared HS256 secret.
    """
    try:
        alg = jwt.get_unverified_header(token).get("alg")
        options = {"require": ["exp", "sub"]}
        issuer = f"{settings.supabase_url}/auth/v1" if settings.supabase_url else None

        if alg == "HS256":
            if not settings.supabase_jwt_secret:
                raise _unauthorized("Token signing is not configured")
            return jwt.decode(
                token,
                settings.supabase_jwt_secret,
                algorithms=["HS256"],
                audience="authenticated",
                issuer=issuer,
                options=options,
            )

        if alg in ASYMMETRIC and settings.supabase_url:
            client = _jwks_client(f"{settings.supabase_url}/auth/v1/.well-known/jwks.json")
            key = client.get_signing_key_from_jwt(token).key
            return jwt.decode(
                token,
                key,
                algorithms=ASYMMETRIC,
                audience="authenticated",
                issuer=issuer,
                options=options,
            )
    except HTTPException:
        raise
    except Exception as exc:  # reason goes to the server log only
        logger.warning("Token rejected: %s: %s", type(exc).__name__, exc)
        raise _unauthorized("Invalid or expired token") from None
    logger.warning(
        "Token rejected: alg=%s, SUPABASE_URL set=%s, JWT secret set=%s",
        alg,
        bool(settings.supabase_url),
        bool(settings.supabase_jwt_secret),
    )
    raise _unauthorized("Invalid or expired token")


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> AuthUser:
    if credentials is None:
        raise _unauthorized()
    claims = decode_token(credentials.credentials, settings)
    return AuthUser(id=claims["sub"], email=claims.get("email"))

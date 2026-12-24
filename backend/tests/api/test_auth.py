import time

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi.testclient import TestClient

from app.core import security
from app.core.config import Settings, get_settings
from app.main import app

SECRET = "test-secret-which-is-long-enough-for-hs256"
URL = "https://example.supabase.co"


def make_settings() -> Settings:
    return Settings(supabase_url=URL, supabase_jwt_secret=SECRET)


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = make_settings
    yield TestClient(app)
    app.dependency_overrides.clear()


def claims(**over):
    base = {
        "sub": "user-123",
        "email": "dami@example.com",
        "aud": "authenticated",
        "iss": f"{URL}/auth/v1",
        "exp": int(time.time()) + 3600,
    }
    base.update(over)
    return base


def bearer(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def test_me_without_token_is_401(client):
    assert client.get("/me").status_code == 401


def test_me_with_valid_hs256_token(client):
    token = jwt.encode(claims(), SECRET, algorithm="HS256")
    r = client.get("/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json() == {"id": "user-123", "email": "dami@example.com"}


def test_expired_token_is_401(client):
    token = jwt.encode(claims(exp=int(time.time()) - 10), SECRET, algorithm="HS256")
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_wrong_audience_is_401(client):
    token = jwt.encode(claims(aud="something-else"), SECRET, algorithm="HS256")
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_wrong_signature_is_401(client):
    token = jwt.encode(claims(), "another-secret-that-is-long-enough-123", algorithm="HS256")
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_garbage_token_is_401(client):
    assert client.get("/me", headers=bearer("not-a-jwt")).status_code == 401


def test_me_with_valid_es256_token(client, monkeypatch):
    private = ec.generate_private_key(ec.SECP256R1())

    class FakeKey:
        key = private.public_key()

    class FakeClient:
        def get_signing_key_from_jwt(self, token):
            return FakeKey()

    monkeypatch.setattr(security, "_jwks_client", lambda url: FakeClient())
    token = jwt.encode(claims(), private, algorithm="ES256", headers={"kid": "k1"})
    r = client.get("/me", headers=bearer(token))
    assert r.status_code == 200
    assert r.json()["id"] == "user-123"

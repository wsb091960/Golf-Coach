import base64
import hashlib
import hmac
import json
import os
import tempfile
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.routers import auth
from app.services.golf_google_target import google_app


DEV_ORIGIN = "https://golf-coach-pr31-r2-dev.onrender.com"
SECRET = "development-test-secret-that-is-at-least-32-characters"
NONCE = "a" * 64


def signed_assertion(*, aud=DEV_ORIGIN, email="coach@example.test", nonce=NONCE,
                     issued=None, expiry=None):
    now = int(auth.datetime.now(auth.timezone.utc).timestamp())
    payload = {
        "iss": "wsbco-private-google-login",
        "aud": aud,
        "email": email,
        "nonce": nonce,
        "iat": now if issued is None else issued,
        "exp": now + 120 if expiry is None else expiry,
    }
    encoded = base64.urlsafe_b64encode(json.dumps(payload).encode()).decode().rstrip("=")
    signature = base64.urlsafe_b64encode(
        hmac.new(SECRET.encode(), encoded.encode(), hashlib.sha256).digest()
    ).decode().rstrip("=")
    return encoded + "." + signature


@pytest.fixture
def auth_app():
    temporary = tempfile.TemporaryDirectory()
    engine = create_engine(
        "sqlite:///" + str(Path(temporary.name) / "auth.db"),
        connect_args={"check_same_thread": False},
    )
    Base.metadata.create_all(engine)
    sessions = sessionmaker(engine, expire_on_commit=False)
    app = FastAPI()
    app.add_middleware(auth.GolfOwnerAuthMiddleware)
    app.include_router(auth.router)

    def isolated_db():
        with sessions() as db:
            yield db

    app.dependency_overrides[get_db] = isolated_db
    env = patch.dict(os.environ, {
        "GOLF_GOOGLE_APP": "golf_dev",
        "GOLF_PUBLIC_URL": DEV_ORIGIN,
        "RENDER_SERVICE_ID": "srv-dc9433navr4c73c0gpog",
        "RENDER_EXTERNAL_HOSTNAME": "golf-coach-pr31-r2-dev.onrender.com",
        "GOLF_GOOGLE_SIGNING_KEY": SECRET,
        "GOLF_OWNER_EMAIL": "coach@example.test",
    })
    env.start()
    session_local = patch.object(auth, "SessionLocal", sessions)
    session_local.start()
    try:
        with TestClient(app, base_url=DEV_ORIGIN, follow_redirects=False) as client:
            yield client, sessions
    finally:
        session_local.stop()
        env.stop()
        engine.dispose()
        temporary.cleanup()


def test_dev_selector_fails_closed_for_wrong_service_or_origin(monkeypatch):
    monkeypatch.setenv("GOLF_GOOGLE_APP", "golf_dev")
    monkeypatch.setenv("GOLF_PUBLIC_URL", DEV_ORIGIN)
    monkeypatch.setenv("RENDER_SERVICE_ID", "srv-dc9433navr4c73c0gpog")
    assert google_app() == "golf_dev"
    monkeypatch.setenv("GOLF_PUBLIC_URL", "https://www.busterball.com")
    assert google_app() is None
    monkeypatch.setenv("GOLF_PUBLIC_URL", DEV_ORIGIN)
    monkeypatch.setenv("RENDER_SERVICE_ID", "wrong-service")
    assert google_app() is None


def test_assertion_accepts_only_owner_audience_nonce_and_valid_lifetime(auth_app):
    assert auth.verified_assertion(signed_assertion(), NONCE)["email"] == "coach@example.test"
    for assertion, cookie_nonce in (
        (signed_assertion(aud="https://wsbco-crm.onrender.com"), NONCE),
        (signed_assertion(email="other@example.test"), NONCE),
        (signed_assertion(nonce="b" * 64), NONCE),
        (signed_assertion(expiry=1), NONCE),
    ):
        with pytest.raises(ValueError):
            auth.verified_assertion(assertion, cookie_nonce)


def test_callback_consumes_challenge_once_and_rejects_replay(auth_app):
    client, sessions = auth_app
    with sessions() as db:
        db.add(auth.LoginChallenge(
            nonce_hash=auth.digest(NONCE), next_path="/dashboard",
            expires_at=auth.now_utc() + timedelta(minutes=5),
        ))
        db.commit()
    client.cookies.set(auth.CHALLENGE_COOKIE, NONCE)
    body = {"assertion": signed_assertion()}
    accepted = client.post("/auth/google/complete", data=body, headers={"Origin": DEV_ORIGIN})
    assert accepted.status_code == 303
    assert accepted.headers["location"] == "/dashboard"
    assert auth.SESSION_COOKIE in accepted.headers.get("set-cookie", "")
    replayed = client.post("/auth/google/complete", data=body, headers={"Origin": DEV_ORIGIN})
    assert replayed.status_code == 303
    assert replayed.headers["location"] == "/login?error=expired"
    with sessions() as db:
        sessions_created = db.scalars(select(auth.GolfSession)).all()
        assert len(sessions_created) == 1


def test_callback_denies_wrong_audience_without_creating_session(auth_app):
    client, sessions = auth_app
    with sessions() as db:
        db.add(auth.LoginChallenge(
            nonce_hash=auth.digest(NONCE), next_path="/dashboard",
            expires_at=auth.now_utc() + timedelta(minutes=5),
        ))
        db.commit()
    client.cookies.set(auth.CHALLENGE_COOKIE, NONCE)
    response = client.post("/auth/google/complete", data={
        "assertion": signed_assertion(aud="https://wsbco-crm.onrender.com")
    }, headers={"Origin": DEV_ORIGIN})
    assert response.headers["location"] == "/login?error=expired"
    with sessions() as db:
        assert db.scalars(select(auth.GolfSession)).all() == []


def test_authenticated_mutation_rejects_cross_site_origin(auth_app):
    client, sessions = auth_app
    token = "c" * 64
    with sessions() as db:
        db.add(auth.GolfSession(
            token_hash=auth.digest(token), owner_email="coach@example.test",
            expires_at=auth.now_utc() + timedelta(hours=1),
        ))
        db.commit()
    client.cookies.set(auth.SESSION_COOKIE, token)
    denied = client.post("/logout", headers={"Origin": "https://attacker.example"})
    assert denied.status_code == 403
    accepted = client.post("/logout", headers={"Origin": DEV_ORIGIN})
    assert accepted.status_code == 303

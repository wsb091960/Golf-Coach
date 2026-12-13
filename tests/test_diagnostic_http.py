from datetime import timedelta
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
import pytest
from app.routers import auth, diagnostic_preview

@pytest.fixture
def client(monkeypatch):
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    auth.GolfSession.__table__.create(engine)
    sessions = sessionmaker(bind=engine)
    monkeypatch.setattr(auth, "SessionLocal", sessions)
    monkeypatch.setenv("GOLF_OWNER_EMAIL", "coach@example.test")
    monkeypatch.setenv("GCIE_DIAGNOSTIC_PREVIEW", "1")
    monkeypatch.setattr(diagnostic_preview.templates, "TemplateResponse", lambda **kw: __import__("fastapi").responses.HTMLResponse("Synthetic preview"))
    with sessions() as db:
        for token, email, delta in [("a"*64,"coach@example.test",60),("b"*64,"coach@example.test",-60),("c"*64,"other@example.test",60)]:
            db.add(auth.GolfSession(token_hash=auth.digest(token), owner_email=email, expires_at=auth.now_utc()+timedelta(seconds=delta)))
        db.commit()
    app = FastAPI()
    app.add_middleware(auth.GolfOwnerAuthMiddleware)
    app.include_router(diagnostic_preview.router)
    with TestClient(app, base_url="https://testserver") as c:
        yield c
    engine.dispose()

@pytest.mark.parametrize("token,status", [("",401),("bad",401),("b"*64,401),("c"*64,401),("a"*64,200)])
def test_http_session(client, token, status):
    client.cookies.set(auth.SESSION_COOKIE, token)
    response = client.get("/performance-diagnostic")
    assert response.status_code == status
    assert response.headers["cache-control"] == "no-store"

def test_disabled(client, monkeypatch):
    monkeypatch.setenv("GCIE_DIAGNOSTIC_PREVIEW","0")
    client.cookies.set(auth.SESSION_COOKIE,"a"*64)
    assert client.get("/performance-diagnostic").status_code == 404

def test_browser_redirect(client):
    response = client.get("/performance-diagnostic",headers={"accept":"text/html"},follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"].startswith("/login?")

def test_no_write(client):
    client.cookies.set(auth.SESSION_COOKIE,"a"*64)
    assert client.post("/performance-diagnostic",headers={"origin":auth.public_origin()}).status_code == 405
    assert client.post("/performance-diagnostic",headers={"origin":"https://other.example"}).status_code == 403

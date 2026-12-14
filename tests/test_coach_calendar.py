import re
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.routers import auth, coach_calendar as c


@pytest.fixture
def site(monkeypatch, tmp_path):
    for name, value in dict(RENDER_SERVICE_NAME=c.DEV, RENDER_EXTERNAL_HOSTNAME=c.DEV+".onrender.com",
                            GOLF_PUBLIC_URL=c.ORIGIN, GOOGLE_CALENDAR_ENABLED="true",
                            GOOGLE_CALENDAR_CLIENT_ID="test", GOOGLE_CALENDAR_CLIENT_SECRET="x"*32,
                            GOLF_OWNER_EMAIL="owner@example.org").items():
        monkeypatch.setenv(name, value)
    monkeypatch.setattr(c, "DISK", tmp_path)
    monkeypatch.setattr(Path, "is_mount", lambda path: path == tmp_path)
    engine = create_engine("sqlite:///" + str(tmp_path/"sessions.db"))
    auth.GolfSession.__table__.create(engine)
    monkeypatch.setattr(auth, "SessionLocal", sessionmaker(bind=engine))
    with auth.SessionLocal() as db:
        for key in ("a"*64, "b"*64):
            db.add(auth.GolfSession(token_hash=auth.digest(key), owner_email=auth.owner_email(),
                                    expires_at=auth.now_utc()+timedelta(hours=1)))
        db.commit()
    app = FastAPI()
    app.add_middleware(auth.GolfOwnerAuthMiddleware)
    app.get("/dashboard", name="dashboard")(lambda: None)
    app.include_router(c.router)
    replies = {c.INFO: (200, dict(email=auth.owner_email(), email_verified=True)),
               c.PROBE: (200, dict(kind="calendar#events")), c.REVOKE: (200, {}),
               c.TOKEN: (200, dict(access_token="private-access", refresh_token="private-refresh",
                                   scope=c.SCOPE, expires_in=3600))}
    calls = []

    def fake(method, url, **kw):
        calls.append((url, kw))
        status, payload = replies[url]
        return httpx.Response(status, json=payload)

    monkeypatch.setattr(httpx, "request", fake)
    with TestClient(app, base_url=c.ORIGIN, follow_redirects=False) as browser:
        browser.cookies.set(auth.SESSION_COOKIE, "a"*64)
        browser.headers["origin"] = c.ORIGIN
        page = browser.get(c.PAGE + "/settings")
        assert page.status_code == 200
        csrf = re.search('name="csrf" value="([^"]+)"', page.text)[1]
        browser.action = lambda action: browser.post(c.PAGE+"/"+action, data={"csrf":csrf})
        browser.replies, browser.calls = replies, calls
        yield browser
    engine.dispose()


def begin(site):
    redirect = site.action("connect")
    assert redirect.status_code == 303
    args = parse_qs(urlsplit(redirect.headers["location"]).query)
    assert args["redirect_uri"] == [c.ORIGIN+c.CALLBACK]
    assert args["code_challenge_method"] == ["S256"]
    assert args["access_type"] == ["offline"]
    assert "client_secret" not in args
    return dict(state=args["state"][0], code="synthetic")


def test_lifecycle(site):
    query = begin(site)
    assert site.get(c.CALLBACK, params=query).status_code == 303
    assert site.get(c.CALLBACK, params=query).status_code == 400
    target = c.DISK/".coach-calendar.enc"
    assert b"private-" not in target.read_bytes()
    assert target.stat().st_mode & 0o777 == 0o600
    assert "Connected" in site.get(c.PAGE + "/settings").text
    with c.vault() as (data, save):
        assert c.access_token(data, save) == "private-access"
    assert len(site.calls) == 3
    site.replies[c.TOKEN] = (200, dict(access_token="new", expires_in=3600))
    assert site.action("verify").status_code == 303
    assert site.calls[-2][1]["headers"]["Authorization"] == "Bearer new"
    site.replies[c.REVOKE] = (500, {})
    assert site.action("disconnect").status_code == 502
    assert "Connected" in site.get(c.PAGE + "/settings").text
    site.replies[c.REVOKE] = (200, {})
    assert site.action("disconnect").status_code == 303
    assert site.calls[-1][1]["data"] == {"token": "private-refresh"}
    assert "Calendar disconnected" in site.get(c.PAGE + "/settings").text


@pytest.mark.parametrize("key", ["RENDER_SERVICE_NAME","RENDER_EXTERNAL_HOSTNAME","GOLF_PUBLIC_URL",
                                 "GOOGLE_CALENDAR_ENABLED","GOOGLE_CALENDAR_CLIENT_SECRET"])
def test_fail_closed(site, monkeypatch, key):
    monkeypatch.setenv(key, "wrong")
    assert site.get(c.PAGE + "/settings").status_code == 404


def test_owner_and_state(site):
    assert site.post(c.PAGE+"/connect", data={"csrf":"bad"}).status_code == 403
    site.headers["origin"] = "https://elsewhere.invalid"
    assert site.action("connect").status_code == 403
    site.headers["origin"] = c.ORIGIN
    query = begin(site)
    assert site.get(c.CALLBACK, params=dict(query,state="bad")).status_code == 400
    site.cookies.set(auth.SESSION_COOKIE, "b"*64)
    assert site.get(c.CALLBACK, params=query).status_code == 400
    site.cookies.clear()
    assert site.get(c.PAGE + "/settings").status_code == 401
    assert site.get(c.CALLBACK, params=query).status_code == 401
    assert not site.calls


@pytest.mark.parametrize("case", ["expired","denied","wrong_owner","unverified","no_refresh","scope","api"])
def test_rejection(site, case):
    q = begin(site)
    if case == "expired":
        with c.vault() as (data, save):
            data["pending"]["until"] = 0
            save()
    elif case == "denied":
        q["error"] = "access_denied"
    elif case == "wrong_owner":
        site.replies[c.INFO][1]["email"] = "other@example.org"
    elif case == "unverified":
        site.replies[c.INFO][1]["email_verified"] = False
    elif case == "no_refresh":
        del site.replies[c.TOKEN][1]["refresh_token"]
    elif case == "scope":
        site.replies[c.TOKEN][1]["scope"] = "email"
    else:
        site.replies[c.PROBE] = (403, {"error":"private-detail"})
    r = site.get(c.CALLBACK, params=q)
    assert r.status_code in (400,403,409,502)
    assert "private-" not in r.text
    assert "Calendar disconnected" in site.get(c.PAGE + "/settings").text


def test_rotation_and_expiry(site):
    assert site.get(c.CALLBACK, params=begin(site)).status_code == 303
    site.replies[c.TOKEN][1]["refresh_token"] = "rotated"
    with c.vault() as (data, save):
        data["token"]["expiry"] = 0
        c.access_token(data, save)
    site.replies[c.TOKEN] = (400, {"error":"invalid_grant"})
    assert site.action("verify").status_code == 409
    assert site.calls[-1][1]["data"]["refresh_token"] == "rotated"
    assert "Calendar disconnected" in site.get(c.PAGE + "/settings").text


def test_corrupt_storage(site):
    begin(site)
    (c.DISK/".coach-calendar.enc").write_bytes(b"broken")
    assert site.get(c.PAGE + "/settings").status_code == 503


def test_logs_suppress_callback():
    record = c.logging.makeLogRecord({"msg": "GET %s", "args": (c.CALLBACK+"?code=sensitive",)})
    assert not c.HideCode().filter(record)
    record.args = ("/dashboard",)
    assert c.HideCode().filter(record)


def test_missing_disk(site, monkeypatch):
    monkeypatch.setattr(Path, "is_mount", lambda path: False)
    assert site.get(c.PAGE + "/settings").status_code == 404

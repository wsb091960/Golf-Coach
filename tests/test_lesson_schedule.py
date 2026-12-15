from datetime import datetime, timedelta, timezone
from unittest.mock import Mock

import httpx
import pytest
from fastapi import HTTPException

from app.routers import lesson_schedule as s
from app.routers import coach_calendar as c, auth
from test_coach_calendar import site


@pytest.fixture
def calendar(site, monkeypatch):
    monkeypatch.setenv("ONLINE_INSTRUCTION_ENABLED","1")
    site.app.include_router(s.router)
    site.app.state.video_intake_enabled = True
    monkeypatch.setattr(s,"lessons",lambda: {"A":"Player One", "B":"Player Two"})
    with c.vault() as (data, save):
        data["token"] = {"access":"test","expiry":s.time.time()+3600}
        save()
    events = {}
    def google(method,url,**kw):
        assert url.startswith(c.PROBE)
        assert kw["headers"]["Authorization"] == "Bearer test"
        key = url.split("/")[-1]
        if method == "GET":
            if url == c.PROBE:
                when = kw["params"]["timeMin"]
                return httpx.Response(200,json={"items":[e for e in events.values()
                    if e["start"]["dateTime"] == when]})
            return httpx.Response(200 if key in events else 404,json=events.get(key,{}))
        assert kw["params"] == {"sendUpdates":"none"}
        if method == "POST":
            payload = kw["json"]
            assert payload["id"] not in events and "attendees" not in payload
            events[payload["id"]] = dict(payload,etag="v1")
        else:
            assert kw["headers"]["If-Match"] == events[key]["etag"]
            if method == "DELETE":
                del events[key]
                return httpx.Response(204)
            assert method == "PATCH"
            events[key].update(kw["json"],etag="v2")
        return httpx.Response(200,json={})
    monkeypatch.setattr(httpx,"request",google)
    csrf = c.authorize(Mock(cookies={auth.SESSION_COOKIE:"a"*64},
                       state=Mock(golf_owner=auth.owner_email())))
    def coach(action="view",lesson="A",**kw):
        return site.post(c.PAGE+"/lessons",json=dict(lesson=lesson,csrf=csrf,action=action,**kw))
    site.coach = coach
    site.events = events
    site.token = coach("invite").json()["link"].split("#")[1]
    site.guest = lambda **kw: site.post(s.STUDENT,headers={"x-scheduling-link":site.token},json=kw)
    return site


def future(days):
    return (datetime.now(timezone.utc)+timedelta(days=days)).strftime("%Y-%m-%dT10:00")


def test_lifecycle(calendar):
    b=calendar
    assert "Schedule video lessons" in b.get(c.PAGE + "/settings").text
    assert b.get(c.PAGE+"/lessons").status_code==200
    a,btime = future(2),future(3)
    for t in (a,a,btime):
        assert b.coach("offer",slot=t).status_code==200
    b.coach("offer",lesson="B",slot=a)
    b.cookies.clear()
    assert b.get(s.STUDENT).status_code==200
    assert b.coach().status_code==401
    first,second=b.guest().json()["slots"]
    assert b.guest(action="book",slot="invented").status_code==409
    assert b.guest(action="book",slot=first).json()["start"]==first
    key=next(iter(b.events))
    assert b.guest(action="book",slot=first).status_code==409
    assert b.guest(action="book",slot=second,version="v1").json()["start"]==second
    assert list(b.events)==[key]
    assert b.guest(action="cancel",version="v1").status_code==409
    assert b.guest(action="cancel",version="v2").json()["start"] is None
    assert not b.events
    assert b.guest(action="book",slot=first).status_code==200
    assert key not in b.events


def test_access(calendar):
    b=calendar
    assert b.post(c.PAGE+"/lessons",json={}).status_code==403
    assert b.post(s.STUDENT,json={}).status_code==403
    assert b.guest(lesson="B").status_code==403
    assert b.guest(action="offer",slot=future(1)).status_code==403
    assert b.guest(action="invite").status_code==403
    assert "Player" not in b.guest().text
    b.headers["origin"]="https://example.org"
    assert b.guest().status_code==403
    b.headers["origin"]=c.ORIGIN
    b.coach("revoke")
    assert b.guest().status_code==403


def test_conflict(calendar):
    b=calendar
    first=b.coach("offer",slot=future(2)).json()["slots"][0]
    b.coach("offer",lesson="B",slot=future(2))
    assert b.coach("book",slot=first).status_code==200
    assert b.coach("book",lesson="B",slot=first).status_code==409
    assert len(b.events)==1
    assert b.coach("cancel",version="v1").status_code==200
    assert not b.events


@pytest.mark.parametrize("wall",["2027-03-14T02:15","2027-11-07T01:30","bad"])
def test_bad_time(wall):
    with pytest.raises(HTTPException) as err:
        s.start_time(wall)
    assert err.value.status_code==422


def test_offsets(monkeypatch):
    class Fixed(datetime):
        @classmethod
        def now(cls,tz):
            return cls(2027,1,1,tzinfo=tz)
    monkeypatch.setattr(s,"datetime",Fixed)
    assert s.start_time("2027-02-05T09:00")=="2027-02-05T17:00:00+00:00"
    assert s.start_time("2027-06-05T09:00")=="2027-06-05T16:00:00+00:00"


def test_expiry_and_rotation(calendar, monkeypatch):
    b = calendar
    new = b.coach("invite").json()["link"].split("#")[1]
    assert b.guest().status_code == 403
    b.token = new
    assert b.guest().status_code == 200
    later = s.time.time() + 8 * 86400
    monkeypatch.setattr(s.time, "time", lambda: later)
    assert b.guest().status_code == 403


def test_read_timeout_does_not_duplicate(calendar, monkeypatch):
    b = calendar
    slot = b.coach("offer", slot=future(2)).json()["slots"][0]
    with monkeypatch.context() as mp:
        mp.setattr(s, "read", Mock(side_effect=HTTPException(503)))
        assert b.guest(action="book", slot=slot).status_code == 503
    assert b.guest(action="book", slot=slot).status_code == 409
    assert b.guest().json()["start"] == slot
    assert len(b.events) == 1


def test_master_events(calendar, monkeypatch):
    b = calendar
    slot = b.coach("offer", slot=future(2)).json()["slots"][0]
    assert b.coach("book", slot=slot).status_code == 200
    other = b.coach("offer", lesson="B", slot=future(3)).json()["slots"][0]
    event = next(iter(b.events.values()))
    commitment = dict(id="external", summary="Personal commitment",
                      start={"dateTime":other}, end={"dateTime":(datetime.fromisoformat(other)+timedelta(hours=1)).isoformat()})
    calls = []
    def listing(access, method, **kwargs):
        assert method == "GET"
        calls.append(kwargs["params"])
        if len(calls) == 1:
            return {"items":[event, commitment], "nextPageToken":"next"}
        return {"items":[event, dict(commitment,id="cancelled",status="cancelled")]}
    monkeypatch.setattr(s,"api",listing)
    params = dict(start=datetime.now(timezone.utc).isoformat(),
                  end=(datetime.now(timezone.utc)+timedelta(days=7)).isoformat())
    response = b.get(c.PAGE+"/events",params=params)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    rows = response.json()["events"]
    assert len([e for e in rows if e["extendedProps"]["kind"]=="lesson"]) == 1
    assert len([e for e in rows if e["extendedProps"]["kind"]=="commitment"]) == 1
    assert any(e["extendedProps"]["kind"]=="offer" and e["extendedProps"]["lesson"]=="B" for e in rows)
    assert all(not e["editable"] for e in rows)
    assert calls[1]["pageToken"] == "next"
    b.cookies.clear()
    assert b.get(c.PAGE+"/events",params=params).status_code in (401,403)
    assert len(calls) == 2


@pytest.mark.parametrize("start,end",[
    ("bad","bad"), ("2027-01-01","2027-01-02"),
    ("2027-01-02T00:00:00Z","2027-01-01T00:00:00Z"),
    ("2027-01-01T00:00:00Z","2027-06-01T00:00:00Z")])
def test_master_invalid_range(start,end):
    with pytest.raises(HTTPException) as err:
        s.master_events(start,end)
    assert err.value.status_code == 422

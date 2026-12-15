"""Video lesson appointments. Google owns event state, SQLite owns access and offers."""
import hashlib
import secrets
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict
from app.database import DATABASE_PATH
from app.routers import coach_calendar as cal

router = APIRouter(include_in_schema=False)
PACIFIC = ZoneInfo("America/Los_Angeles")
UTC = timezone.utc
DURATION = timedelta(minutes=30)
STUDENT = "/learn/schedule"


def start_time(value):
    try:
        wall = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise HTTPException(422, "Choose a date and time.")
    local = wall.replace(tzinfo=PACIFIC)
    if local.utcoffset() != local.replace(fold=1).utcoffset():
        raise HTTPException(422, "Choose a time outside the daylight saving change.")
    instant = local.astimezone(UTC)
    if not datetime.now(UTC) < instant < datetime.now(UTC) + timedelta(days=365):
        raise HTTPException(422, "Choose a future time within one year.")
    return instant.isoformat()


def api(access, method, suffix="", **kwargs):
    headers = {"Authorization": "Bearer " + access, **kwargs.pop("headers", {})}
    try:
        response = httpx.request(method, cal.PROBE + suffix, headers=headers, timeout=8, **kwargs)
        if method == "GET" and suffix and response.status_code in (404, 410):
            return None
        if response.status_code in (409, 412):
            raise HTTPException(409, "Appointment changed. Refresh to see the latest times.")
        if response.status_code in (200, 201, 204):
            return {} if response.status_code == 204 else response.json()
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(503, "Could not confirm Google Calendar status. Refresh before retrying.")


def read(access, key):
    event = api(access, "GET", "/" + key, params={"fields":"id,status,etag,start,end,extendedProperties"})
    if not event or event.get("status") == "cancelled":
        return None
    if event.get("extendedProperties", {}).get("private", {}).get("wsbco") != key:
        raise HTTPException(409, "Calendar event identity mismatch.")
    return event


def free(access, start, exclude=None):
    end = datetime.fromisoformat(start) + DURATION
    result = api(access, "GET", params=dict(timeMin=start, timeMax=end.isoformat(),
        singleEvents="true", fields="items(id,transparency,status),nextPageToken"))
    return not result.get("nextPageToken") and not any(
        item["id"] != exclude and item.get("transparency") != "transparent"
        and item.get("status") != "cancelled" for item in result.get("items", []))


def change(access, key, current, start, title):
    params = {"sendUpdates":"none"}
    headers = {"If-Match":current["etag"]} if current else {}
    if start is None:
        if current:
            api(access, "DELETE", "/" + key, headers=headers, params=params)
        if read(access, key):
            raise HTTPException(503, "Cancellation unconfirmed. Refresh.")
        return None
    end = (datetime.fromisoformat(start) + DURATION).isoformat()
    if current and current["start"].get("dateTime") and datetime.fromisoformat(
            current["start"]["dateTime"]) == datetime.fromisoformat(start):
        return current
    if not free(access, start, key):
        raise HTTPException(409, "This time is busy. Choose another time.")
    body = dict(start=dict(dateTime=start), end=dict(dateTime=end))
    if current:
        api(access, "PATCH", "/" + key, headers=headers, params=params, json=body)
    else:
        body.update(id=key, summary=title, visibility="private", reminders=dict(useDefault=False),
                    extendedProperties={"private":{"wsbco":key}})
        api(access, "POST", params=params, json=body)
    saved = read(access, key)
    if not saved or any(datetime.fromisoformat(saved[k]["dateTime"]) != datetime.fromisoformat(
            body[k]["dateTime"]) for k in ("start","end")):
        raise HTTPException(503, "Appointment unconfirmed. Refresh.")
    return saved


def lessons():
    """Read-only projection. The first video lesson inherits its CRM registration key."""
    if not DATABASE_PATH:
        raise HTTPException(503, "Lesson database unavailable.")
    with closing(sqlite3.connect(DATABASE_PATH.as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute("""
            WITH video AS (
                SELECT c.student_id, c.id, c.session_date,
                       row_number() OVER (PARTITION BY c.student_id ORDER BY c.created_at,c.id) AS seq
                FROM sessions c
                WHERE lower(trim(c.session_type)) IN ('video lesson', 'online instruction')
                  OR EXISTS (SELECT 1 FROM online_submissions o
                             WHERE o.session_id=c.id AND o.student_id=c.student_id)
            )
            SELECT s.id, trim(s.first_name || ' ' || s.last_name), r.crm_contact_id,
                   v.id, v.seq, coalesce(v.session_date,date(r.created_at))
            FROM students s LEFT JOIN crm_student_links r ON r.student_id=s.id
            LEFT JOIN video v ON v.student_id=s.id
            WHERE r.crm_contact_id IS NOT NULL OR v.id IS NOT NULL
            ORDER BY 6 DESC,2,4""")
        choices = {}
        for student, name, contact, session, seq, day in rows:
            source = (f"crm/{contact}" if contact is not None and seq in (None,1)
                      else f"session/{session}")
            key = digest(f"{student}/{source}")
            kind = "Video lesson" if session else "CRM registration"
            choices[key] = f"{name} · {kind} · {day} · {key[:6]}"
        return choices


class Action(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=150)
    action: str = "view"
    lesson: str = ""
    slot: str = ""
    version: str = ""
    csrf: str = ""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def schedule(cmd, token=None):
    coach = token is None
    # The vault's process-shared lock spans conflict check, mutation and read-back.
    with cal.vault() as (data, save), closing(sqlite3.connect(
            cal.DISK / ".appointments.sqlite", isolation_level=None)) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS links(
            lesson TEXT PRIMARY KEY, secret TEXT UNIQUE, expires INTEGER, event TEXT)""")
        db.execute("""CREATE TABLE IF NOT EXISTS offers(
            lesson TEXT, slot TEXT, PRIMARY KEY(lesson,slot))""")
        lesson = cmd.lesson
        if not coach:
            row = db.execute("SELECT lesson FROM links WHERE secret=? AND expires>?",
                             (digest(token), time.time())).fetchone()
            if not row or lesson or cmd.action not in ("view","book","cancel"):
                raise HTTPException(403, "Request a current scheduling link from your coach.")
            lesson = row[0]
        choices = lessons()
        if coach and not lesson and cmd.action == "view":
            return {"lessons":choices}
        if lesson not in choices:
            raise HTTPException(404, "Lesson unavailable.")
        db.execute("INSERT OR IGNORE INTO links(lesson) VALUES(?)", (lesson,))
        key, expires = db.execute("SELECT event, expires FROM links WHERE lesson=?", (lesson,)).fetchone()
        if cmd.action in ("invite","revoke"):
            secret = secrets.token_urlsafe(32)
            expires = int(time.time()) + 7*86400 if cmd.action == "invite" else 0
            db.execute("UPDATE links SET secret=?,expires=? WHERE lesson=?",
                       (digest(secret) if expires else None, expires, lesson))
            return {"link":cal.ORIGIN+STUDENT+"#"+secret if expires else ""}
        access = cal.access_token(data, save)
        current = read(access, key) if key else None
        now = datetime.now(UTC).isoformat()
        if cmd.action == "offer":
            slot = start_time(cmd.slot)
            if not free(access, slot):
                raise HTTPException(409, "This time is already busy.")
            db.execute("INSERT OR IGNORE INTO offers VALUES(?,?)", (lesson,slot))
        elif cmd.action == "withdraw":
            db.execute("DELETE FROM offers WHERE lesson=? AND slot=?", (lesson,cmd.slot))
        elif cmd.action in ("book","cancel"):
            if cmd.version != (current["etag"] if current else ""):
                raise HTTPException(409, "Appointment changed. Refresh before continuing.")
            if current and (not current["start"].get("dateTime") or
                    datetime.fromisoformat(current["start"]["dateTime"]) <= datetime.now(UTC)):
                raise HTTPException(409, "Only upcoming appointments can be changed.")
            slot = None
            if cmd.action == "book":
                if not db.execute("SELECT 1 FROM offers WHERE lesson=? AND slot=? AND slot>?",
                                  (lesson,cmd.slot,now)).fetchone():
                    raise HTTPException(409, "This time is no longer offered.")
                slot = cmd.slot
                if not key:
                    key = secrets.token_hex(16)
                    db.execute("UPDATE links SET event=? WHERE lesson=?", (key,lesson))
            if key:
                current = change(access,key,current,slot,("Golf lesson · " if cal.IS_PROD else "Golf lesson · Dev · ") + lesson[:6])
                if not current:
                    db.execute("UPDATE links SET event=NULL WHERE lesson=?", (lesson,))
        elif cmd.action != "view":
            raise HTTPException(422, "Unknown action.")
        result = {}
        if coach:
            result["linked"] = bool(expires and expires > time.time())
        result["slots"] = [r[0] for r in db.execute(
            "SELECT slot FROM offers WHERE lesson=? AND slot>? ORDER BY slot", (lesson,now))]
        result["start"] = current["start"].get("dateTime") if current else None
        result["version"] = current["etag"] if current else ""
        return result


@router.get(cal.PAGE + "/lessons")
@router.get(STUDENT)
def page(request: Request):
    if not cal.enabled():
        raise HTTPException(404)
    csrf = "" if request.url.path == STUDENT else cal.authorize(request)
    if csrf:
        from fastapi.responses import RedirectResponse
        with cal.vault() as (data, _):
            if "token" not in data:
                return RedirectResponse(cal.PAGE + "/settings", 303)
    return cal.templates.TemplateResponse(request=request, name="schedule.html", context={"csrf":csrf})


@router.post(cal.PAGE + "/lessons")
def owner(request: Request, cmd: Action):
    cal.authorize(request, cmd.csrf)
    return schedule(cmd)


@router.post(STUDENT)
def student(request: Request, cmd: Action):
    if not cal.enabled() or request.headers.get("origin") != cal.ORIGIN:
        raise HTTPException(403)
    token = request.headers.get("x-scheduling-link", "")
    if len(token) != 43:
        raise HTTPException(403, "Open your private scheduling link.")
    return schedule(cmd,token)


def master_events(start, end):
    """Owner-only projection of primary calendar events and existing lesson offers."""
    try:
        lower, upper = (datetime.fromisoformat(v.replace("Z", "+00:00")) for v in (start, end))
        if lower.tzinfo is None or upper.tzinfo is None or not timedelta(0) < upper-lower <= timedelta(days=93):
            raise ValueError()
    except (ValueError, OverflowError):
        raise HTTPException(422, "Choose a timezone-aware calendar range of up to 93 days.")
    lower, upper = lower.astimezone(UTC), upper.astimezone(UTC)
    choices = lessons()
    with cal.vault() as (data, save):
        access = cal.access_token(data, save)
        mapping, offers = {}, []
        path = cal.DISK / ".appointments.sqlite"
        if path.exists():
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "links" in tables:
                    mapping = {event: lesson for lesson, event in db.execute(
                        "SELECT lesson,event FROM links WHERE event IS NOT NULL") if lesson in choices}
                if "offers" in tables:
                    offers = list(db.execute("SELECT lesson,slot FROM offers"))
        events, seen, page = [], set(), None
        for _ in range(20):
            params = dict(timeMin=lower.isoformat(), timeMax=upper.isoformat(),
                          singleEvents="true", maxResults=250, showDeleted="false",
                          fields="nextPageToken,items(id,summary,status,start,end,etag,transparency,extendedProperties)")
            if page:
                params["pageToken"] = page
            result = api(access, "GET", params=params)
            for item in result.get("items", []):
                key = item.get("id")
                if not key or key in seen or item.get("status") == "cancelled":
                    continue
                begin, finish = item.get("start", {}), item.get("end", {})
                a, b = begin.get("dateTime") or begin.get("date"), finish.get("dateTime") or finish.get("date")
                if not a or not b:
                    continue
                seen.add(key)
                lesson = mapping.get(key)
                if item.get("extendedProperties", {}).get("private", {}).get("wsbco") != key:
                    lesson = None
                events.append(dict(id=key, title=choices[lesson] if lesson else item.get("summary") or "Google Calendar commitment",
                                   start=a, end=b, allDay="date" in begin,
                                   editable=False, extendedProps=dict(kind="lesson" if lesson else "commitment",
                                   lesson=lesson, version=item.get("etag") if lesson else None,
                                   busy=item.get("transparency") != "transparent")))
            page = result.get("nextPageToken")
            if not page:
                break
        else:
            raise HTTPException(503, "Calendar range contains too many events. Choose a shorter range.")
        for lesson, slot in offers:
            if lesson not in choices:
                continue
            try:
                instant = datetime.fromisoformat(slot)
                if instant.tzinfo is None or not max(lower, datetime.now(UTC)) <= instant < upper:
                    continue
            except (ValueError, TypeError):
                continue
            events.append(dict(id="offer-"+digest(lesson+"/"+slot), title="Offered · "+choices[lesson],
                               start=instant.isoformat(), end=(instant+DURATION).isoformat(),
                               allDay=False, editable=False, extendedProps=dict(kind="offer", lesson=lesson,
                               busy=False, availabilityVerified=False)))
        return {"events": events, "calendar": "primary", "timeZone": "America/Los_Angeles"}


@router.get(cal.PAGE + "/events")
def owner_events(request: Request, start: str, end: str):
    cal.authorize(request)
    from fastapi.responses import JSONResponse
    return JSONResponse(master_events(start, end), headers={"Cache-Control": "no-store"})

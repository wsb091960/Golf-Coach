"""Google Calendar connection for approved single-owner Render deployments."""
import base64
import fcntl
import hashlib
import hmac
import json
import logging
import os
import secrets
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from fastapi import APIRouter, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from app.routers.auth import SESSION_COOKIE, owner_email, public_origin

DEV = "golf-coach-pr31-r2-dev"
PROD = "Golf-Coach"
PROD_ORIGIN = "https://www.busterball.com"
IS_PROD = os.getenv("RENDER_SERVICE_ID") == "srv-da6gfs2jnfac73aklojg"
ORIGIN = PROD_ORIGIN if IS_PROD else f"https://{DEV}.onrender.com"
PAGE = "/coach-calendar"
CALLBACK = "/auth/google/calendar/callback"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
INFO = "https://openidconnect.googleapis.com/v1/userinfo"
PROBE = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
SCOPE = "https://www.googleapis.com/auth/calendar.events.owned"
DISK = Path("/var/data" if IS_PROD else "/opt/render/project/src/app/data")
router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory="app/templates")


class HideCode(logging.Filter):
    def filter(self, record):
        return CALLBACK not in record.getMessage()


def enabled():
    if IS_PROD:
        allowed = (os.getenv("RENDER_SERVICE_NAME") == PROD
                   and os.getenv("RENDER_EXTERNAL_HOSTNAME") == "wsbco-golf-coach.onrender.com"
                   and os.getenv("GOOGLE_CALENDAR_PRODUCTION") == "1"
                   and os.getenv("GOLF_PUBLIC_URL", "").rstrip("/") == PROD_ORIGIN
                   and os.getenv("ONLINE_INSTRUCTION_ENABLED") == "1")
    else:
        allowed = (os.getenv("RENDER_SERVICE_NAME") == DEV
                   and os.getenv("RENDER_EXTERNAL_HOSTNAME") == DEV + ".onrender.com")
    return (allowed
            and public_origin() == ORIGIN
            and os.getenv("GOOGLE_CALENDAR_ENABLED", "").lower() in ("1", "true", "yes")
            and bool(os.getenv("GOOGLE_CALENDAR_CLIENT_ID"))
            and len(os.getenv("GOOGLE_CALENDAR_CLIENT_SECRET", "")) >= 20
            and DISK.is_mount())


def authorize(request, csrf=None):
    if not enabled():
        raise HTTPException(404)
    session = request.cookies.get(SESSION_COOKIE)
    if not session or getattr(request.state, "golf_owner", None) != owner_email():
        raise HTTPException(403)
    binding = hmac.new(session.encode(), b"coach-calendar", "sha256").hexdigest()
    if csrf is not None and (request.headers.get("origin") != ORIGIN
                             or not hmac.compare_digest(binding.encode(), csrf.encode())):
        raise HTTPException(403)
    return binding


def client():
    return dict(client_id=os.environ["GOOGLE_CALENDAR_CLIENT_ID"].strip(),
                client_secret=os.environ["GOOGLE_CALENDAR_CLIENT_SECRET"].strip())


@contextmanager
def vault():
    # Domain separation from login and OAuth. Only ciphertext lives on disk.
    cfg = client()
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=cfg["client_id"].encode(),
               info=("calendar/v1/" + owner_email()).encode()).derive(cfg["client_secret"].encode())
    cipher = Fernet(base64.urlsafe_b64encode(key))
    path = DISK / ".coach-calendar.enc"
    try:
        with (DISK / ".coach-calendar.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = json.loads(cipher.decrypt(path.read_bytes())) if path.exists() else {}

            def save():
                with tempfile.NamedTemporaryFile(dir=DISK, delete=False) as tmp:
                    tmp.write(cipher.encrypt(json.dumps(data).encode()))
                    tmp.flush()
                    os.fsync(tmp.fileno())
                os.replace(tmp.name, path)

            yield data, save
    except (OSError, InvalidToken, ValueError):
        raise HTTPException(503, "Calendar storage unavailable. Check the persistent disk and original credentials.") from None


def google(url, **kwargs):
    try:
        response = httpx.request("POST" if "data" in kwargs else "GET", url,
                                 timeout=8, follow_redirects=False, **kwargs)
        if url == REVOKE and response.status_code == 200:
            return {}
        result = response.json()
        if not isinstance(result, dict):
            raise ValueError()
        if response.status_code == 400 and result.get("error") == "invalid_grant":
            raise HTTPException(409, "Google authorization expired. Reconnect Calendar.")
        if response.status_code == 200:
            return result
    except (httpx.HTTPError, ValueError):
        pass
    raise HTTPException(502, "Google request failed. Check Calendar API access and retry.")


def verify(access):
    headers = {"Authorization": "Bearer " + access}
    user = google(INFO, headers=headers)
    if user.get("email_verified") is not True or user.get("email", "").lower() != owner_email():
        raise HTTPException(403, "Choose the verified Golf Coach owner account.")
    # Request only the response type. No event contents or calendar writes.
    result = google(PROBE, headers=headers, params={"maxResults": 1, "fields": "kind"})
    if result.get("kind") != "calendar#events":
        raise HTTPException(502, "Calendar verification failed.")


def credentials(result, previous=None):
    access = result.get("access_token")
    refresh = result.get("refresh_token") or previous
    ttl = result.get("expires_in")
    if not access or not refresh or not isinstance(ttl, int) or ttl <= 60:
        raise HTTPException(409, "Incomplete Google grant. Reconnect with offline access.")
    if "scope" in result and SCOPE not in result["scope"].split():
        raise HTTPException(403, "Calendar permission required.")
    return dict(access=access, refresh=refresh, expiry=time.time() + ttl)


def access_token(data, save, force=False):
    token = data.get("token")
    if not token:
        raise HTTPException(409, "Connect Calendar first.")
    if force or token["expiry"] <= time.time() + 60:
        try:
            result = google(TOKEN, data=dict(**client(), grant_type="refresh_token",
                                             refresh_token=token["refresh"]))
        except HTTPException as exc:
            if exc.status_code == 409:
                data.clear()
                save()
            raise
        token = credentials(result, token["refresh"])
        data["token"] = token
        save()
    return token["access"]


@router.get(PAGE)
def calendar_home(request: Request):
    authorize(request)
    with vault() as (data, _):
        return RedirectResponse(PAGE + (("/lessons" if IS_PROD else "/master") if "token" in data else "/settings"), 303)


@router.get(PAGE + "/settings")
def status(request: Request):
    binding = authorize(request)
    with vault() as (data, _):
        return templates.TemplateResponse(request=request, name="coach_calendar.html",
            context=dict(page_title="Coach’s Calendar", csrf=binding,
                         connected="token" in data, verified=data.get("verified")))


@router.post(PAGE + "/connect")
def connect(request: Request, csrf: str = Form(...)):
    binding = authorize(request, csrf)
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    with vault() as (data, save):
        data["pending"] = dict(state=state, binding=binding, verifier=verifier, until=time.time()+600)
        save()
    args = dict(client_id=client()["client_id"], redirect_uri=ORIGIN + CALLBACK,
                response_type="code", scope="openid email " + SCOPE, access_type="offline",
                prompt="consent", login_hint=owner_email(), state=state,
                code_challenge=challenge, code_challenge_method="S256")
    return RedirectResponse(AUTH + "?" + urlencode(args), 303)


@router.get(CALLBACK)
def callback(request: Request):
    binding = authorize(request)
    query = request.query_params
    with vault() as (data, save):
        p = data.get("pending")
        if (not p or p["until"] < time.time() or p["binding"] != binding
                or len(query.getlist("state")) != 1
                or not secrets.compare_digest(query["state"].encode(), p["state"].encode())):
            raise HTTPException(400, "Invalid or expired request. Start again from Coach’s Calendar.")
        del data["pending"]
        save()
        if "error" in query or len(query.getlist("code")) != 1 or not query.get("code"):
            raise HTTPException(400, "Authorization cancelled. Return to Coach’s Calendar.")
        result = google(TOKEN, data=dict(**client(), code=query["code"], code_verifier=p["verifier"],
                                        redirect_uri=ORIGIN + CALLBACK, grant_type="authorization_code"))
        token = credentials(result)
        verify(token["access"])
        data.update(token=token, verified=time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()))
        save()
    logging.info("Coach Calendar owner and Calendar API verified")
    return RedirectResponse(PAGE, 303)


@router.post(PAGE + "/verify")
def check(request: Request, csrf: str = Form(...)):
    authorize(request, csrf)
    with vault() as (data, save):
        verify(access_token(data, save, force=True))
        data["verified"] = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())
        save()
    logging.info("Coach Calendar refresh and Calendar API verified")
    return RedirectResponse(PAGE + "/settings", 303)


@router.post(PAGE + "/disconnect")
def disconnect(request: Request, csrf: str = Form(...)):
    authorize(request, csrf)
    with vault() as (data, save):
        if "token" in data:
            google(REVOKE, data={"token": data["token"]["refresh"]})
        data.clear()
        save()
    return RedirectResponse(PAGE, 303)


@router.get(PAGE + "/master")
def master_calendar_page(request: Request):
    authorize(request)
    if IS_PROD:
        raise HTTPException(404)
    with vault() as (data, _):
        if "token" not in data:
            return RedirectResponse(PAGE + "/settings", 303)
    return templates.TemplateResponse(request=request, name="master_calendar.html",
        context=dict(page_title="Coach’s Calendar"))

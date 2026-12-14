"""Owner-only Google sign-in with one-use challenges and revocable Golf Coach sessions.

The private Google Apps Script web app signs a short-lived assertion only after
Google identifies its owner. The webhook key used for golf intake cannot log in.
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
import os
import re
import secrets
from collections import defaultdict, deque
from threading import Lock
import time
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import Column, DateTime, String, delete, update
from sqlalchemy.orm import Session
from starlette.middleware.base import BaseHTTPMiddleware

from app.database import Base, SessionLocal, get_db

router = APIRouter()
templates = Jinja2Templates(directory='app/templates')
SESSION_COOKIE = '__Host-golf_session'
CHALLENGE_COOKIE = '__Host-golf_login'
SESSION_SECONDS = 12 * 60 * 60
CHALLENGE_SECONDS = 5 * 60
login_attempts = defaultdict(deque)
attempts_lock = Lock()


class GolfSession(Base):
    __tablename__ = 'golf_auth_sessions'
    token_hash = Column(String(64), primary_key=True)
    owner_email = Column(String(255), nullable=False)
    expires_at = Column(DateTime, nullable=False, index=True)


class LoginChallenge(Base):
    __tablename__ = 'golf_login_challenges'
    nonce_hash = Column(String(64), primary_key=True)
    next_path = Column(String(1024), nullable=False, default='/dashboard')
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)


def now_utc():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def owner_email():
    return os.getenv('GOLF_OWNER_EMAIL', 'williamsburton@gmail.com').strip().lower()


def public_origin():
    return os.getenv('GOLF_PUBLIC_URL', 'https://www.busterball.com').rstrip('/')


def safe_next(value):
    value = value or '/dashboard'
    if any(ord(c) < 32 for c in value):
        return '/dashboard'
    value = value.strip()
    if (not value.startswith('/') or value.startswith('//') or '\\' in value
            or any(ord(c) < 32 for c in value) or len(value) > 1024):
        return '/dashboard'
    parsed = urlsplit(value)
    if parsed.scheme or parsed.netloc or parsed.path.startswith(('/auth/', '/logout', '/login')):
        return '/dashboard'
    return value


def configured_login_url():
    value = os.getenv('GOLF_GOOGLE_LOGIN_URL', '').strip()
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or parsed.hostname != 'script.google.com'
            or not re.fullmatch(r'/macros/s/[A-Za-z0-9_-]+/exec', parsed.path)
            or parsed.query or parsed.fragment):
        return ''
    return value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def service_endpoint(path, method):
    if path == "/learn/schedule" and method in {"GET", "POST"}:
        from app.routers.coach_calendar import enabled
        return enabled()
    if path in {'/', '/send-your-swing', '/login', '/auth/google/start', '/health'} and method in {'GET', 'HEAD'}:
        return True
    # The isolated branch preview exposes only a read-only synthetic coaching
    # screen. The flag is set on the preview service only; all other paths
    # continue to require the normal owner login.
    if (os.getenv('GOLF_PREVIEW_MODE') == '1'
            and path == '/swing-analysis/preview/coaching'
            and method in {'GET', 'HEAD'}):
        return True
    # Machine-to-machine CRM student creation is authenticated by its own shared key.
    if path == '/integrations/crm/students' and method == 'POST':
        return True
    if path == '/auth/google/complete' and method == 'POST':
        return True
    # The standalone MCP accepts only user-supplied launch metrics and notes;
    # it has no student/session/database tools and must be reachable to MCP clients.
    if path in {'/mcp', '/mcp/'} and method == 'POST':
        return True
    if path.startswith('/static/') and method in {'GET', 'HEAD'}:
        return True
    if path.startswith(('/media-assets/mediapipe/', '/media-assets/tesseract/')) and method in {'GET', 'HEAD'}:
        return True
    return False


def same_origin_mutation(request):
    origin = request.headers.get('origin', '')
    if origin == public_origin():
        return True
    # A privacy-preserving Referrer-Policy can suppress Origin on a genuine
    # same-origin navigation POST. Sec-Fetch-Site is set by the browser and
    # cannot be supplied by cross-site page scripts. Never accept same-site.
    return origin in {'', 'null'} and request.headers.get('sec-fetch-site') == 'same-origin'


class GolfOwnerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        request.state.golf_owner = None
        request.state.golf_student = None
        request.state.online_instruction_enabled = os.getenv('ONLINE_INSTRUCTION_ENABLED') == '1'
        token = request.cookies.get(SESSION_COOKIE, '')
        if re.fullmatch(r'[a-f0-9]{64}', token):
            with SessionLocal() as db:
                session = db.get(GolfSession, digest(token))
                if session and session.expires_at > now_utc() and session.owner_email == owner_email():
                    request.state.golf_owner = session.owner_email
        # Student sessions authorize only the dedicated /learn namespace.
        # All existing workspace and media routes remain owner-only.
        from app.online_instruction import student_for_cookie, student_endpoint, invite_endpoint
        student_path = student_endpoint(request.url.path)
        invite_path = invite_endpoint(request.url.path, request.method)
        if request.state.online_instruction_enabled and student_path:
            request.state.golf_student = student_for_cookie(request)
        public = service_endpoint(request.url.path, request.method) or invite_path
        if (student_path or request.url.path.startswith('/online-instruction')) and not request.state.online_instruction_enabled:
            response = JSONResponse({'detail': 'Online instruction is not available yet.'}, status_code=404)
        elif not public and not request.state.golf_owner and not (student_path and request.state.golf_student):
            if student_path and request.method in {'GET', 'HEAD'} and 'text/html' in request.headers.get('accept', ''):
                response = templates.TemplateResponse(request=request, name='online_student.html',
                    context={'mode': 'invite', 'valid': False}, status_code=401)
            elif request.method in {'GET', 'HEAD'} and 'text/html' in request.headers.get('accept', ''):
                destination = safe_next(request.url.path + ('?' + request.url.query if request.url.query else ''))
                response = RedirectResponse('/login?' + urlencode({'next': destination}), status_code=303)
            else:
                response = JSONResponse({'detail': 'Sign in to your private workspace.'}, status_code=401)
        elif ((not public or student_path) and request.method not in {'GET', 'HEAD', 'OPTIONS'}
              and not same_origin_mutation(request)):
            response = JSONResponse({'detail': 'Please submit changes from your Golf Coach portal.'}, status_code=403)
        else:
            response = await call_next(request)
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Content-Security-Policy'] = "frame-ancestors 'none'"
        response.headers['Referrer-Policy'] = (
            'same-origin' if request.url.path.startswith('/coach-calendar') else 'no-referrer')
        if not request.url.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'no-store'
        return response


@router.get('/login')
def login(request: Request, next: str = '/dashboard', error: str = ''):
    errors = {
        'expired': 'Your sign-in expired. Please try again.',
        'account': 'This Google account does not have access to this workspace.',
        'unavailable': 'Sign-in is being prepared. Please try again shortly.',
    }
    return templates.TemplateResponse(request=request, name='golf_login.html', context={
        'signed_in': bool(getattr(request.state, 'golf_owner', None)),
        'next_path': safe_next(next), 'login_error': errors.get(error, ''),
    })


@router.get('/auth/google/start')
def start_google_login(request: Request, next: str = '/dashboard', db: Session = Depends(get_db)):
    google_url = configured_login_url()
    secret = os.getenv('GOLF_GOOGLE_SIGNING_KEY', '').strip()
    if not google_url or len(secret) < 32:
        return RedirectResponse('/login?error=unavailable', status_code=303)
    ip = request.client.host if request.client else 'unknown'
    with attempts_lock:
        moment = time.monotonic()
        # Bound both per-client traffic and the in-memory client index.
        for old_ip in [key for key, values in login_attempts.items() if not values or values[-1] <= moment - 600]:
            del login_attempts[old_ip]
        if ip not in login_attempts and len(login_attempts) >= 10000:
            return JSONResponse({'detail': 'Please try signing in shortly.'}, status_code=429)
        attempts = login_attempts[ip]
        while attempts and attempts[0] <= moment - 600:
            attempts.popleft()
        if len(attempts) >= 30:
            return JSONResponse({'detail': 'Please try signing in shortly.'}, status_code=429)
        attempts.append(moment)
    nonce = secrets.token_hex(32)
    now = now_utc()
    db.execute(delete(LoginChallenge).where(LoginChallenge.expires_at < now))
    db.execute(delete(GolfSession).where(GolfSession.expires_at < now))
    db.add(LoginChallenge(nonce_hash=digest(nonce), next_path=safe_next(next),
                          expires_at=now + timedelta(seconds=CHALLENGE_SECONDS)))
    db.commit()
    response = RedirectResponse(google_url + '?' + urlencode({'app': 'golf', 'nonce': nonce}), status_code=303)
    response.set_cookie(CHALLENGE_COOKIE, nonce, max_age=CHALLENGE_SECONDS,
                        secure=True, httponly=True, samesite='none', path='/')
    return response


def verified_assertion(assertion, cookie_nonce):
    """Check signature, account, audience, lifetime and browser-bound challenge."""
    secret = os.getenv('GOLF_GOOGLE_SIGNING_KEY', '').strip()
    if len(secret) < 32 or not re.fullmatch(r'[a-f0-9]{64}', cookie_nonce):
        raise ValueError('Missing sign-in configuration or browser challenge')
    if len(assertion) > 4096 or assertion.count('.') != 1:
        raise ValueError('Invalid assertion')
    encoded, signature = assertion.split('.')
    if not re.fullmatch(r'[A-Za-z0-9_-]+', encoded + signature):
        raise ValueError('Invalid encoding')
    expected = base64.urlsafe_b64encode(hmac.new(secret.encode(), encoded.encode(), hashlib.sha256).digest()).decode().rstrip('=')
    if not hmac.compare_digest(signature, expected):
        raise ValueError('Invalid signature')
    payload = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
    now = int(datetime.now(timezone.utc).timestamp())
    issued, expiry = payload.get('iat'), payload.get('exp')
    if (not isinstance(issued, int) or not isinstance(expiry, int)
            or expiry <= now or issued > now + 30 or now - issued > CHALLENGE_SECONDS
            or expiry - issued > CHALLENGE_SECONDS or expiry <= issued):
        raise ValueError('Expired assertion')
    if payload.get('iss') != 'wsbco-private-google-login' or payload.get('aud') != public_origin():
        raise ValueError('Invalid audience')
    if payload.get('email', '').lower() != owner_email():
        raise ValueError('Account not allowed')
    if not hmac.compare_digest(str(payload.get('nonce', '')), cookie_nonce):
        raise ValueError('Invalid challenge')
    return payload


@router.post('/auth/google/complete')
async def complete_google_login(request: Request, db: Session = Depends(get_db)):
    # The assertion stays in an HTTPS POST body, never a URL, log or browser history.
    try:
        body_length = int(request.headers.get('content-length', '0'))
    except ValueError:
        body_length = 8193
    if body_length > 8192:
        return RedirectResponse('/login?error=expired', status_code=303)
    form = await request.form()
    nonce = request.cookies.get(CHALLENGE_COOKIE, '')
    try:
        verified_assertion(str(form.get('assertion', '')), nonce)
    except (ValueError, TypeError, KeyError, AttributeError, UnicodeError, json.JSONDecodeError):
        return RedirectResponse('/login?error=expired', status_code=303)
    challenge = db.get(LoginChallenge, digest(nonce))
    now = now_utc()
    if not challenge or challenge.used_at or challenge.expires_at <= now:
        return RedirectResponse('/login?error=expired', status_code=303)
    destination = safe_next(challenge.next_path)
    consumed = db.execute(update(LoginChallenge).where(
        LoginChallenge.nonce_hash == digest(nonce), LoginChallenge.used_at.is_(None),
        LoginChallenge.expires_at > now).values(used_at=now))
    if consumed.rowcount != 1:
        db.rollback()
        return RedirectResponse('/login?error=expired', status_code=303)
    token = secrets.token_hex(32)
    db.add(GolfSession(token_hash=digest(token), owner_email=owner_email(),
                      expires_at=now + timedelta(seconds=SESSION_SECONDS)))
    db.commit()
    response = RedirectResponse(destination, status_code=303)
    response.set_cookie(SESSION_COOKIE, token, max_age=SESSION_SECONDS,
                        secure=True, httponly=True, samesite='lax', path='/')
    response.delete_cookie(CHALLENGE_COOKIE, secure=True, httponly=True, samesite='none', path='/')
    return response


@router.post('/logout')
def logout(request: Request, db: Session = Depends(get_db)):
    token = request.cookies.get(SESSION_COOKIE, '')
    if token:
        db.execute(delete(GolfSession).where(GolfSession.token_hash == digest(token)))
        db.commit()
    response = RedirectResponse('/', status_code=303)
    response.delete_cookie(SESSION_COOKIE, secure=True, httponly=True, samesite='lax', path='/')
    return response

"""Development-only guest intake. Guest requests never select a student or lesson."""
import hashlib
import os
import secrets
import tempfile
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4
from fastapi import Form, Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy import Column, String, Boolean, ForeignKey, select
from app.database import Base, DATABASE_PATH, SessionLocal, engine, get_db
from app.models import CRMStudentLink, CoachingSession, Student, SessionVideo
from app.routers.auth import public_origin, same_origin_mutation
from app.routers.crm_sync import CRMStudentPayload
from app.services.media_storage import r2_enabled
from app.video_store import VIDEO_STORAGE
from .provision import Provisioner, ORIGIN
from .security import COOKIE, Redeem, digest, valid

SLOTS = {"FO1", "FO2", "DTL1", "DTL2"}


class IntakeLesson(Base):
    __tablename__ = "intake_lessons"
    id = Column(String(36), primary_key=True)
    session_id = Column(String(64), ForeignKey("sessions.id"), unique=True, nullable=False)
    submitted = Column(Boolean, nullable=False, default=False)


class Clip(Base):
    __tablename__ = "intake_clips"
    lesson = Column(String(36), primary_key=True)
    slot = Column(String(4), primary_key=True)
    video = Column(String(64), ForeignKey("session_videos.id"), nullable=False, unique=True)
    sha = Column(String(64), nullable=False)


class OnformConsent(Base):
    __tablename__ = "intake_onform_consent"
    lesson = Column(String(36), ForeignKey("intake_lessons.id", ondelete="CASCADE"), primary_key=True)

class Registration(CRMStudentPayload):
    lesson_id: UUID
    lesson_type: str
    handedness: str = "Unknown"



def install(app, clock=time.time):
    if public_origin() != ORIGIN or not DATABASE_PATH or not r2_enabled():
        raise RuntimeError("Requires private development storage")
    key = os.environ["GOLF_INTAKE_SYNC_KEY"]
    signing = os.environ["GOLF_INTAKE_SIGNING_KEY"]
    if len(key) < 32 or signing == key:
        raise RuntimeError("Independent integration secrets required")
    Base.metadata.create_all(engine, tables=[IntakeLesson.__table__, Clip.__table__, OnformConsent.__table__])

    app.state.video_intake_enabled = True
    from .wiring import install_lifecycle, invitation_issued
    install_lifecycle(app, DATABASE_PATH, ORIGIN)

    def exists(lesson):
        with SessionLocal() as db:
            row = db.get(IntakeLesson, lesson)
            return row is not None and not row.submitted

    store = Provisioner(str(DATABASE_PATH), signing.encode(), exists, clock)

    def service(request: Request):
        if not secrets.compare_digest(request.headers.get("x-intake-key", "").encode(), key.encode()):
            raise HTTPException(403, "Service authentication required")

    def origin(request: Request):
        if request.headers.get("origin") != ORIGIN:
            raise HTTPException(403, "Origin denied")

    def coach(request: Request):
        if not getattr(request.state, "golf_owner", None):
            raise HTTPException(401, "Coach sign-in required")
        if not same_origin_mutation(request):
            raise HTTPException(403, "Origin denied")

    @app.post("/coach/video-lessons/create", dependencies=[Depends(coach)])
    def create_manual(student_id: str = Form(...), request_id: UUID = Form(...), db=Depends(get_db)):
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if not db.get(Student, student_id):
            raise HTTPException(404, "Student unavailable")
        ref = str(request_id)
        lesson = db.get(IntakeLesson, ref)
        if lesson:
            session = db.get(CoachingSession, lesson.session_id)
            if not session or session.student_id != student_id:
                raise HTTPException(409, "Lesson belongs to another student")
        else:
            session = CoachingSession(id=str(uuid4()), student_id=student_id,
                                      name="Free video golf lesson", session_type="Video Lesson")
            db.add(session)
            db.flush()
            db.add(IntakeLesson(id=ref, session_id=session.id))
        db.commit()
        return RedirectResponse("/coach/intake#lesson-" + ref, status_code=303)

    @app.post("/coach/video-lessons/{lesson}/invitation", dependencies=[Depends(coach)])
    def manual_invitation(lesson: UUID, action: str = Form(...), request_id: UUID = Form(...)):
        ref = str(lesson)
        if not exists(ref):
            raise HTTPException(409, "Lesson unavailable")
        if action == "revoke":
            store.revoke(ref)
            return RedirectResponse("/coach/intake", status_code=303)
        if action not in {"generate", "renew"}:
            raise HTTPException(422, "Invalid action")
        try:
            if action == "generate":
                with closing(store.connect()) as conn:
                    prior = conn.execute("SELECT request_id FROM intake_invitation_requests WHERE lesson=? ORDER BY rowid DESC LIMIT 1", (ref,)).fetchone()
                identifier = prior[0] if prior else "manual"
            else:
                identifier = str(request_id)
            invitation = store.provision(ref, identifier, renew=action == "renew")
            invitation_issued(DATABASE_PATH, ref)
        except (LookupError, ValueError):
            raise HTTPException(409, "Invitation unavailable. Renew the invitation to replace it.")
        from html import escape
        url = escape(invitation["url"], quote=True)
        return HTMLResponse(f'<title>Lesson invitation</title><h1>Lesson invitation</h1>'
            f'<label>Private upload link <input id="invite" readonly value="{url}"></label>'
            '<button onclick="navigator.clipboard.writeText(document.getElementById(&quot;invite&quot;).value)">Copy link</button>'
            '<p><a href="/coach/intake">Video Lessons</a></p>', headers={"Cache-Control":"no-store", "Referrer-Policy":"no-referrer"})

    def authorized(request: Request):
        origin(request)
        token = request.cookies.get(COOKIE)
        if valid(token):
            with closing(store.connect()) as conn:
                row = conn.execute("SELECT g.lesson FROM intake_sessions s JOIN intake_grants g ON g.hash=s.grant_hash WHERE s.hash=?", (digest(token),)).fetchone()
            if row and store.authorize(token, row[0]) and exists(row[0]):
                return row[0]
        raise HTTPException(403, "Upload session unavailable")

    @app.post("/integrations/crm/lessons", dependencies=[Depends(service)])
    def provision(p: Registration, db=Depends(get_db)):
        if not p.email or p.lesson_type not in {"Free video golf lesson","Full swing analysis","Driver and tee shots","Iron play","Chipping and pitching","Putting","Golf swing fundamentals"}:
            raise HTTPException(422, "Missing lesson details")
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        ref = str(p.lesson_id)
        row = db.get(IntakeLesson, ref)
        link = db.get(CRMStudentLink, p.crm_contact_id)
        email = p.email.lower().strip()
        if link:
            student = db.get(Student, link.student_id)
            if not student or student.email.lower().strip() != email:
                raise HTTPException(409, "Review student mapping")
        else:
            from sqlalchemy import func
            if row or db.scalar(select(Student.id).where(func.lower(Student.email) == email)):
                raise HTTPException(409, "Review existing student")
            student = Student(id=str(uuid4()), first_name=p.first_name, last_name=p.last_name,
                              email=email, phone=p.phone, primary_goal=p.primary_goal, handedness=p.handedness)
            db.add(student)
            db.flush()
            db.add(CRMStudentLink(crm_contact_id=p.crm_contact_id, student_id=student.id))
        if row:
            session = db.get(CoachingSession, row.session_id)
            if not session or session.student_id != student.id or row.submitted:
                raise HTTPException(409, "Lesson unavailable")
        else:
            session = CoachingSession(id=str(uuid4()), student_id=student.id, name=p.lesson_type, session_type="Video Lesson")
            db.add(session)
            db.flush()
            db.add(IntakeLesson(id=ref, session_id=session.id))
        db.commit()
        try:
            invite = store.provision(ref, "registration")
            invitation_issued(DATABASE_PATH, ref)
            return invite
        except (ValueError, LookupError):
            raise HTTPException(409, "Invitation unavailable")

    def verified(db, ref):
        return set(db.scalars(select(Clip.slot).join(SessionVideo, Clip.video == SessionVideo.id)
                   .join(IntakeLesson, IntakeLesson.session_id == SessionVideo.session_id)
                   .where(Clip.lesson == ref, IntakeLesson.id == ref)))

    @app.post("/integrations/crm/lesson-status", dependencies=[Depends(service)])
    def status(payload: dict, db=Depends(get_db)):
        ref = str(payload.get("lesson_id", ""))
        lesson = db.get(IntakeLesson, ref)
        with closing(store.connect()) as conn:
            row = conn.execute("SELECT expiry, used, revoked FROM intake_grants WHERE lesson=? ORDER BY expiry DESC LIMIT 1", (ref,)).fetchone()
        if not lesson or not row:
            raise HTTPException(404)
        access = "revoked" if row[2] else "expired" if clock() >= row[0] else "redeemed" if row[1] else "unused"
        with closing(store.connect()) as conn:
            stage = conn.execute("SELECT status FROM intake_lifecycle WHERE lesson=?", (ref,)).fetchone()[0]
        return dict(stage=stage, session_id=lesson.session_id, verified=sorted(verified(db, ref)), submitted=lesson.submitted, expires_at=row[0], access=access)

    @app.get("/learn/upload")
    def landing():
        return HTMLResponse(Path(__file__).with_name("upload.html").read_text(), headers={"Cache-Control":"no-store"})

    @app.post("/learn/upload-access/redeem", dependencies=[Depends(origin)])
    def redeem(payload: Redeem):
        result = store.redeem(payload.token)
        if not result:
            raise HTTPException(410, "Invitation expired or already used")
        token, ttl = result
        response = JSONResponse({"authorized": True}, headers={"Cache-Control":"no-store"})
        response.set_cookie(COOKIE, token, secure=True, httponly=True, samesite="strict", path="/", max_age=ttl)
        return response

    @app.post("/learn/upload-access/logout", dependencies=[Depends(origin)])
    def logout(request: Request):
        store.logout(request.cookies.get(COOKIE))
        response = JSONResponse({"signed_out": True})
        response.delete_cookie(COOKIE, secure=True, httponly=True, samesite="strict", path="/")
        return response

    @app.post("/learn/clip")
    async def upload(request: Request, slot: str, ref=Depends(authorized)):
        mime = request.headers.get("content-type")
        if slot not in SLOTS or mime not in {"video/mp4","video/quicktime"}:
            raise HTTPException(422, "Select an MP4 or MOV slot")
        from urllib.parse import unquote
        filename = Path(unquote(request.headers.get("x-clip-filename", "")).replace("\\", "/")).name
        if len(filename) > 255 or any(ord(ch) < 32 or ord(ch) == 127 for ch in filename):
            raise HTTPException(422, "Invalid clip filename")
        size = 0
        sha = hashlib.sha256()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "clip"
            with path.open("wb") as output:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > 500_000_000:
                        raise HTTPException(413)
                    sha.update(chunk)
                    output.write(chunk)
            with path.open("rb") as stream:
                if stream.read(12)[4:8] != b"ftyp":
                    raise HTTPException(422, "Invalid video")
            def save():
                with SessionLocal() as db:
                    existing = db.get(Clip, (ref, slot))
                    if existing:
                        if existing.sha == sha.hexdigest():
                            return {"saved": slot, "duplicate": True}
                        raise HTTPException(409, "Slot occupied")
                    vid = str(uuid4())
                    name = "r2__" + vid + (".mp4" if mime == "video/mp4" else ".mov")
                    VIDEO_STORAGE.save_file(name, path, mime)
                    try:
                        db.rollback()
                        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
                        if authorized(request) != ref or db.get(Clip, (ref, slot)):
                            raise HTTPException(409, "Upload no longer available")
                        session = db.get(CoachingSession, db.get(IntakeLesson, ref).session_id)
                        db.add(SessionVideo(id=vid, session_id=session.id, student_id=session.student_id,
                            title=slot, camera_view="Face On" if slot.startswith("FO") else "Down the Line",
                            stored_filename=name, original_filename=filename or slot+name[-4:], content_type=mime, source="Student upload"))
                        db.flush()
                        db.add(Clip(lesson=ref, slot=slot, video=vid, sha=sha.hexdigest()))
                        db.flush()
                    except Exception:
                        db.rollback()
                        VIDEO_STORAGE.delete(name)
                        raise
                    db.commit()
                    return {"saved": slot, "duplicate": False}
            return await run_in_threadpool(save)

    @app.post("/learn/submit")
    def submit(onform_consent: bool = False, ref=Depends(authorized), db=Depends(get_db)):
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        lesson = db.get(IntakeLesson, ref)
        if lesson.submitted or verified(db, ref) != SLOTS:
            raise HTTPException(409, "Four verified clips required")
        from app.swing_analysis_store import create_analysis
        session = db.get(CoachingSession, lesson.session_id)
        clips = list(db.scalars(select(Clip).where(Clip.lesson == ref).order_by(Clip.slot)))
        if not session or len(clips) != 4:
            raise HTTPException(409, "Incomplete lesson")
        for clip in clips:
            video = db.get(SessionVideo, clip.video)
            if (not video or video.student_id != session.student_id or
                    video.session_id != session.id or video.source != "Student upload"):
                raise HTTPException(409, "Review clip association")
            create_analysis(db, video.id, commit=False)
        if onform_consent:
            db.add(OnformConsent(lesson=ref))
        lesson.submitted = True
        db.commit()
        store.revoke(ref)
        return {"submitted": True}

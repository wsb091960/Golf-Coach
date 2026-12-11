"""Install the requested synthetic lesson only on the dedicated development service."""
import base64
import hashlib
import os
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from sqlalchemy import select

from app.database import SessionLocal
from app.intake.portal import Clip, IntakeLesson, OnformConsent, ORIGIN, SLOTS
from app.models import CoachingSession, SessionVideo, Student
from app.routers.auth import public_origin
from app.services.media_storage import r2_enabled
from app.swing_analysis_store import create_analysis
from app.video_store import VIDEO_STORAGE


def demo_id(label):
    return str(uuid5(NAMESPACE_URL, ORIGIN + "/synthetic/ipad-onform-v1/" + label))


def install():
    if (os.getenv("RENDER_SERVICE_NAME") != "golf-coach-pr31-r2-dev"
            or public_origin() != ORIGIN or not r2_enabled()):
        return
    ref = demo_id("lesson")
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if db.get(IntakeLesson, ref):
            return
        goal = "Synthetic Onform workflow test"
        student = db.scalars(select(Student).where(Student.first_name == "iPad",
            Student.last_name == "Test Golfer", Student.primary_goal == goal)).one_or_none()
        if student is None:
            student = Student(id=demo_id("golfer"), first_name="iPad", last_name="Test Golfer", primary_goal=goal)
            db.add(student)
            db.flush()
        session = CoachingSession(id=demo_id("session"), student_id=student.id,
            name="iPad Onform Test", session_type="Video Lesson")
        db.add(session)
        db.flush()
        lesson = IntakeLesson(id=ref, session_id=session.id)
        db.add(lesson)
        db.flush()
        data = base64.b64decode(Path(__file__).with_name("green.mp4.b64").read_bytes())
        sha = hashlib.sha256(data).hexdigest()
        for slot in sorted(SLOTS):
            vid = demo_id(slot)
            key = "r2__" + vid + ".mp4"
            VIDEO_STORAGE.save_bytes(key, data, "video/mp4")
            if VIDEO_STORAGE.read_bytes(key) != data:
                raise RuntimeError("Synthetic clip readback failed")
            db.add(SessionVideo(id=vid, session_id=session.id, student_id=student.id,
                title=slot + " synthetic playback test", source="Student upload",
                camera_view="Face On" if slot.startswith("FO") else "Down the Line",
                original_filename="iPad-Test-" + slot + ".mp4", stored_filename=key,
                content_type="video/mp4"))
            db.flush()
            db.add(Clip(lesson=ref, slot=slot, video=vid, sha=sha))
            create_analysis(db, vid, commit=False)
        db.add(OnformConsent(lesson=ref))
        lesson.submitted = True
        db.commit()
        print("iPad Onform Test ready: four synthetic clips verified in private storage", flush=True)

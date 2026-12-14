"""Temporary GC-CALENDAR-04 synthetic lesson for device testing on Render Dev."""
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta
from uuid import NAMESPACE_URL, uuid5

from fastapi import HTTPException
from app.database import SessionLocal
from app.intake.portal import IntakeLesson
from app.models import CoachingSession, Student
from app.routers import lesson_schedule as s


def demo_id(label):
    return str(uuid5(NAMESPACE_URL, s.cal.ORIGIN + "/synthetic/calendar-04/" + label))


def install():
    if not s.cal.enabled() or datetime.now(s.UTC) >= datetime(2026,12,16,tzinfo=s.UTC):
        return
    ref = demo_id("lesson")
    with SessionLocal() as db:
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if db.get(IntakeLesson, ref):
            return
        player = Student(id=demo_id("student"), first_name="Calendar", last_name="Test Golfer",
                         primary_goal="Synthetic scheduling test only")
        db.add(player)
        db.flush()
        session = CoachingSession(id=demo_id("session"), student_id=player.id,
                                  name="GC-CALENDAR-04 Device Test", session_type="Video Lesson")
        db.add(session)
        db.flush()
        db.add(IntakeLesson(id=ref,session_id=session.id))
        db.commit()
    action = lambda **kwargs: s.schedule(s.Action(lesson=ref, **kwargs))
    state = action()
    if state["version"] or state["linked"] or state["slots"]:
        raise RuntimeError("Expected a new test lesson")
    for day in range(22,30):
        for hour in (10,14):
            try:
                state = action(action="offer",slot=f"2026-12-{day}T{hour}:00")
            except HTTPException as exc:
                if exc.status_code == 409 and "busy" in exc.detail:
                    continue
                raise
            if len(state["slots"]) == 4:
                break
        if len(state["slots"]) == 4:
            break
    if len(state["slots"]) < 2:
        raise RuntimeError("Insufficient availability")
    expires = int(time.time()) + 7*86400
    with s.cal.vault(), closing(sqlite3.connect(s.cal.DISK / ".appointments.sqlite")) as conn, conn:
        row = conn.execute("""UPDATE links SET secret=?, expires=?
            WHERE lesson=? AND expires IS NULL AND event IS NULL""",
            ("6079d0e5d125c41126a72e6104d59096d5c5382779897e522235f520864a7ccf", expires, ref))
        if row.rowcount != 1:
            raise RuntimeError("Unexpected link state")
    check = action()
    if check["linked"] and not check["version"] and check["slots"] == state["slots"]:
        print("GC-CALENDAR-04 ready", ref[:6], check["slots"], expires, flush=True)

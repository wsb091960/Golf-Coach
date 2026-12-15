import sqlite3
from contextlib import closing
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base
from app.models import CoachingSession
from app.routers import coach_calendar as c, lesson_schedule as s
from app.routers.crm_sync import CRMStudentPayload, create_student_from_crm
from app.online_instruction import OnlineSubmission
from scripts.calendar_backup import backup
from test_coach_calendar import site, begin


def test_navigation(site, monkeypatch):
    assert site.get(c.PAGE).headers["location"] == "/coach-calendar/settings"
    site.get(c.CALLBACK, params=begin(site))
    assert site.get(c.PAGE).headers["location"] == "/coach-calendar/master"
    monkeypatch.setattr(c, "IS_PROD", True)
    monkeypatch.setattr(c, "enabled", lambda: True)
    assert site.get(c.PAGE).headers["location"] == "/coach-calendar/lessons"
    assert site.get(c.PAGE + "/master").status_code == 404


def test_production_opt_in(site,monkeypatch):
    monkeypatch.setattr(c,"IS_PROD",True)
    monkeypatch.setattr(c,"ORIGIN",c.PROD_ORIGIN)
    monkeypatch.setenv("RENDER_SERVICE_NAME",c.PROD)
    monkeypatch.setenv("RENDER_EXTERNAL_HOSTNAME","wsbco-golf-coach.onrender.com")
    monkeypatch.setenv("GOLF_PUBLIC_URL",c.PROD_ORIGIN)
    monkeypatch.setenv("ONLINE_INSTRUCTION_ENABLED","1")
    assert not c.enabled()
    monkeypatch.setenv("GOOGLE_CALENDAR_PRODUCTION","1")
    assert c.enabled()
    monkeypatch.setenv("GOLF_PUBLIC_URL","https://example.org")
    assert not c.enabled()


def test_read_only_crm_projection_and_backup(tmp_path,monkeypatch):
    path = tmp_path/"source.db"
    engine = create_engine("sqlite:///"+str(path))
    Base.metadata.create_all(engine)
    monkeypatch.setenv("GOLF_CRM_SYNC_KEY","synthetic-test-key")
    monkeypatch.setattr(s,"DATABASE_PATH",path)
    with Session(engine) as db:
        payload = CRMStudentPayload(crm_contact_id=101,first_name="Sample")
        def sync():
            return create_student_from_crm(payload,"synthetic-test-key",db)
        sid = sync()["student_id"]
        assert sync()["already_linked"]
        key, = s.lessons()
        assert "CRM registration" in s.lessons()[key]
        db.add(CoachingSession(id="s1",student_id=sid,session_type="Online Instruction"))
        db.flush()
        db.add(OnlineSubmission(id="o1",student_id=sid,session_id="s1",request_key="rq",goal="test"))
        db.commit()
        assert list(s.lessons()) == [key]
        assert "Video lesson" in s.lessons()[key]
        db.add(CoachingSession(id="s2",student_id=sid,session_type="Video Lesson"))
        db.add(CoachingSession(id="s3",student_id=sid,session_type="Practice"))
        db.commit()
    engine.dispose()
    expected = s.lessons()
    assert len(expected)==2 and key in expected
    target=tmp_path/"snapshot.db"
    assert len(backup(path,target))==64
    assert target.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        backup(path,target)
    monkeypatch.setattr(s,"DATABASE_PATH",target)
    assert s.lessons()==expected
    with closing(sqlite3.connect(target)) as db:
        assert db.execute("SELECT COUNT(*) FROM sessions").fetchone()==(3,)
        assert db.execute("SELECT COUNT(*) FROM online_submissions").fetchone()==(1,)

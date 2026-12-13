import pytest
from sqlalchemy import create_engine, inspect
from sqlalchemy.orm import Session
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.intake.portal import IntakeLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_transactions import create_draft
from app.gcie.diagnostic_online import install_online_schema, link_online_lesson, DiagnosticOnlineLessonLink

def test_online_lesson_link(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"online.db"))
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine)
    install_schema(engine)
    with pytest.raises(ValueError):
        install_online_schema(engine)
    IntakeLesson.__table__.create(engine)
    install_online_schema(engine)
    install_online_schema(engine)
    with Session(engine) as db:
        db.add_all([Student(id="s"),Student(id="other")])
        db.commit()
        db.add_all([CoachingSession(id="session",student_id="s"),CoachingSession(id="wrong",student_id="other")])
        db.commit()
        db.add_all([IntakeLesson(id="lesson",session_id="session"),IntakeLesson(id="wrong-lesson",session_id="wrong")])
        db.commit()
        create_draft(db,"a","s","session")
        db.commit()
        with pytest.raises(ValueError):
            link_online_lesson(db,"a",1,"wrong-lesson")
        link_online_lesson(db,"a",1,"lesson")
        db.commit()
    with Session(engine) as db:
        assert db.get(DiagnosticOnlineLessonLink,"a").lesson_id=="lesson"
        assert link_online_lesson(db,"a",1,"lesson").lesson_id=="lesson"
    engine.dispose()

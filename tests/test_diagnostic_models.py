import pytest
from sqlalchemy import create_engine, event, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, install_schema

def test_additive_persistence(tmp_path):
    engine = create_engine("sqlite:///"+str(tmp_path/"test.db"))
    @event.listens_for(engine,"connect")
    def fk(conn, record):
        conn.execute("PRAGMA foreign_keys=ON")
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    with Session(engine) as db:
        db.add(Student(id="synthetic",first_name="Test"))
        db.commit()
    SessionLesson.__table__.create(engine, checkfirst=True)
    install_schema(engine)
    SessionLesson.__table__.create(engine, checkfirst=True)
    install_schema(engine)
    with Session(engine) as db:
        a=DiagnosticAssessment(student_id="synthetic")
        db.add(a)
        db.flush()
        aid=a.id
        db.add(DiagnosticEvidence(assessment_id=aid,entry_key="pelvic_rotation",kind="screen",origin="observed",source="coach",payload={"left_deg":35,"right_deg":40,"unit":"deg","pain":False}))
        db.commit()
    with Session(engine) as db:
        assert db.get(Student,"synthetic").first_name=="Test"
        assert db.get(DiagnosticAssessment,aid).status=="draft"
        assert db.scalar(select(DiagnosticEvidence)).payload["left_deg"]==35
        db.add(DiagnosticAssessment(student_id="missing"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    assert len(inspect(engine).get_table_names())==7
    engine.dispose()

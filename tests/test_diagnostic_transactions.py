import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.models import Student, CoachingSession
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, install_schema
from app.gcie.diagnostic_transactions import create_draft, append_evidence, approve

def test_transaction_lifecycle(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"transaction.db"))
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    install_schema(engine)
    with Session(engine) as db:
        db.add(Student(id="s"))
        db.commit()
        create_draft(db,"a","s")
        create_draft(db,"a","s")
        db.commit()
        assert db.scalar(select(func.count()).select_from(DiagnosticAssessment))==1
        with pytest.raises(ValueError):
            approve(db,"a",1,"coach")
        append_evidence(db,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
        db.commit()
        with pytest.raises(ValueError):
            append_evidence(db,"a",1,"impact","impact","measured","test",{"club_speed_mph":81})
        assert db.scalar(select(func.count()).select_from(DiagnosticEvidence))==1
        approve(db,"a",2,"coach")
        db.commit()
        assert db.get(DiagnosticAssessment,"a").status=="approved"
        with pytest.raises(ValueError):
            append_evidence(db,"a",3,"impact","impact","measured","test",{"club_speed_mph":82})
    engine.dispose()

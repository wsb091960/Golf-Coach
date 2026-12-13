import pytest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from sqlalchemy import create_engine, select, func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, install_schema
from app.gcie.diagnostic_transactions import create_draft, append_evidence, approve
from app.gcie.diagnostic_fk import enable_foreign_keys, verify_foreign_keys

@pytest.fixture
def engine(tmp_path):
    e=create_engine("sqlite:///"+str(tmp_path/"integrity.db"),connect_args={"timeout":10})
    enable_foreign_keys(e)
    Student.__table__.create(e)
    CoachingSession.__table__.create(e)
    SessionLesson.__table__.create(e)
    install_schema(e)
    verify_foreign_keys(e)
    with Session(e) as db:
        db.add(Student(id="s"))
        db.commit()
        create_draft(db,"a","s")
        db.commit()
        append_evidence(db,"a",1,"initial","impact","measured","test",{"club_speed_mph":80})
        db.commit()
    yield e
    e.dispose()

def test_fk_rejects_orphan(engine):
    with Session(engine) as db:
        db.add(DiagnosticAssessment(id="bad",student_id="missing"))
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    verify_foreign_keys(engine)

@pytest.mark.parametrize("approval",[False,True])
def test_competing_transactions(engine,approval):
    barrier=Barrier(2)
    def submit(index):
        with Session(engine) as db:
            barrier.wait(timeout=5)
            try:
                if approval and index==0:
                    approve(db,"a",2,"coach")
                else:
                    append_evidence(db,"a",2,"next","impact","measured","test",{"club_speed_mph":81+index})
                db.commit()
                return "saved"
            except ValueError:
                db.rollback()
                return "conflict"
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(submit,i) for i in range(2)]
        assert sorted(f.result(timeout=15) for f in futures)==["conflict","saved"]
    with Session(engine) as db:
        a=db.get(DiagnosticAssessment,"a")
        assert a.revision==3
        assert db.scalar(select(func.count()).select_from(DiagnosticEvidence))==(1 if a.status=="approved" else 2)

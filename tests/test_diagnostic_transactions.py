import pytest
from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticEvidence, install_schema
from app.gcie.diagnostic_transactions import create_draft, append_evidence, approve

def test_transaction_lifecycle(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"transaction.db"))
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine, checkfirst=True)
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


def test_outer_rollback_and_restart(tmp_path):
    url="sqlite:///"+str(tmp_path/"rollback.db")
    engine=create_engine(url)
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine, checkfirst=True)
    install_schema(engine)
    with Session(engine) as db:
        db.add(Student(id="s"))
        db.commit()
        create_draft(db,"a","s")
        db.commit()
        append_evidence(db,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
        db.rollback()
    engine.dispose()
    engine=create_engine(url)
    with Session(engine) as db:
        assert db.get(DiagnosticAssessment,"a").revision==1
        assert db.scalar(select(func.count()).select_from(DiagnosticEvidence))==0
        append_evidence(db,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
        db.commit()
        approve(db,"a",2,"coach")
        db.rollback()
    with Session(engine) as db:
        assert db.get(DiagnosticAssessment,"a").status=="draft"
        assert db.get(DiagnosticAssessment,"a").revision==2
    engine.dispose()


def test_concurrent_draft_retry(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    engine=create_engine("sqlite:///"+str(tmp_path/"concurrent.db"),connect_args={"timeout":10})
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine, checkfirst=True)
    install_schema(engine)
    with Session(engine) as db:
        db.add(Student(id="s"))
        db.commit()
    barrier=Barrier(2)
    def submit():
        with Session(engine) as db:
            barrier.wait(timeout=5)
            row=create_draft(db,"same-request","s")
            result=row.id
            db.commit()
            return result
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures=[pool.submit(submit) for _ in range(2)]
        assert [f.result(timeout=15) for f in futures]==["same-request"]*2
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DiagnosticAssessment))==1
    engine.dispose()


def test_persistent_lesson_link(tmp_path):
    from app.gcie.diagnostic_models import DiagnosticLessonLink
    from app.gcie.diagnostic_transactions import link_session_lesson
    engine=create_engine("sqlite:///"+str(tmp_path/"lesson.db"))
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine)
    install_schema(engine)
    with Session(engine) as db:
        db.add(Student(id="s"))
        db.commit()
        db.add(CoachingSession(id="session",student_id="s"))
        db.commit()
        db.add_all([SessionLesson(id="lesson",session_id="session",student_notes="",coach_notes=""),SessionLesson(id="wrong",session_id="other",student_notes="",coach_notes="")])
        db.commit()
        create_draft(db,"a","s","session")
        db.commit()
        with pytest.raises(ValueError):
            link_session_lesson(db,"a",1,"wrong")
        link_session_lesson(db,"a",1,"lesson")
        db.commit()
    with Session(engine) as db:
        assert db.get(DiagnosticLessonLink,"a").lesson_id=="lesson"
        assert db.get(DiagnosticAssessment,"a").revision==2
        link_session_lesson(db,"a",1,"lesson")
        assert db.scalar(select(func.count()).select_from(DiagnosticLessonLink))==1
    engine.dispose()

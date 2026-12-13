import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.intake.portal import IntakeLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_online import install_online_schema
from app.gcie.diagnostic_fk import enable_foreign_keys
from app.gcie.diagnostic_service import DiagnosticService

def test_online_service(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"online-service.db"))
    enable_foreign_keys(engine)
    for model in (Student,CoachingSession,SessionLesson,IntakeLesson):
        model.__table__.create(engine)
    install_schema(engine)
    install_online_schema(engine)
    factory=sessionmaker(bind=engine)
    with factory.begin() as db:
        db.add_all([Student(id="s"),Student(id="other")])
        db.flush()
        db.add_all([CoachingSession(id="session",student_id="s"),CoachingSession(id="wrong",student_id="other")])
        db.flush()
        db.add_all([IntakeLesson(id="lesson",session_id="session",submitted=True),IntakeLesson(id="wrong-lesson",session_id="wrong")])
    owner="coach@example.test"
    service=DiagnosticService(factory,owner)
    service.create(owner,"a","s","session")
    assert service.read_online_lesson(owner,"a")["online_lesson"] is None
    for principal in (None,"student@example.test"):
        with pytest.raises(PermissionError):
            service.associate_online_lesson(principal,"a",1,"lesson")
        with pytest.raises(PermissionError):
            service.read_online_lesson(principal,"a")
    for revision,lesson in [(1,"wrong-lesson"),(1,"missing"),(True,"lesson"),(2,"lesson")]:
        with pytest.raises(ValueError):
            service.associate_online_lesson(owner,"a",revision,lesson)
    saved=service.associate_online_lesson(owner,"a",1,"lesson")
    assert saved["revision"]==2
    assert saved["online_lesson"]=={"id":"lesson","submitted":True}
    engine.dispose()
    assert service.read_online_lesson(owner,"a")==saved
    assert service.associate_online_lesson(owner,"a",1,"lesson")==saved
    service.save(owner,"a",2,"impact","impact","measured","test",{"club_speed_mph":80})
    service.approve_draft(owner,"a",3)
    with pytest.raises(ValueError):
        service.associate_online_lesson(owner,"a",4,"lesson")
    engine.dispose()

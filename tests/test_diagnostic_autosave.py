import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_fk import enable_foreign_keys
from app.gcie.diagnostic_service import DiagnosticService

def test_autosave_replay(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"autosave.db"))
    enable_foreign_keys(engine)
    for model in (Student,CoachingSession,SessionLesson):
        model.__table__.create(engine)
    install_schema(engine)
    factory=sessionmaker(bind=engine)
    with factory.begin() as db:
        db.add(Student(id="s"))
    owner="coach@example.test"
    service=DiagnosticService(factory,owner)
    service.create(owner,"a","s")
    args=("a",1,"impact","impact","measured","test",{"club_speed_mph":80})
    first=service.autosave(owner,*args)
    assert first["acknowledged_revision"]==2 and not first["replayed"]
    engine.dispose()
    retry=service.autosave(owner,*args)
    assert retry["replayed"] and retry["assessment"]["revision"]==2
    with pytest.raises(ValueError):
        service.autosave(owner,*args[:-1],{"club_speed_mph":85})
    with pytest.raises(PermissionError):
        service.autosave(None,*args)
    service.autosave(owner,"a",2,"impact","impact","measured","test",{"club_speed_mph":85})
    retry=service.autosave(owner,*args)
    assert retry["acknowledged_revision"]==2 and retry["assessment"]["revision"]==3
    assert len(retry["assessment"]["evidence"])==2
    assert len(service.audit_history(owner,"a")["events"])==3
    service.approve_draft(owner,"a",3)
    with pytest.raises(ValueError):
        service.autosave(owner,"a",4,"impact","impact","measured","test",{"club_speed_mph":90})
    engine.dispose()

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_fk import enable_foreign_keys
from app.gcie.diagnostic_service import DiagnosticService

def test_audit(tmp_path,monkeypatch):
    engine=create_engine("sqlite:///"+str(tmp_path/"audit.db"))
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
    service.create(owner,"a","s")
    with pytest.raises(ValueError):
        service.approve_draft(owner,"a",1)
    service.save(owner,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
    with monkeypatch.context() as patch:
        def fail(*args):
            raise RuntimeError("audit failure")
        patch.setattr(service,"record_event",fail)
        with pytest.raises(RuntimeError):
            service.approve_draft(owner,"a",2)
    assert service.read(owner,"a")["status"]=="draft"
    assert service.read(owner,"a")["revision"]==2
    service.approve_draft(owner,"a",2)
    engine.dispose()
    history=service.audit_history(owner,"a")
    assert history["status"]=="approved"
    assert [(e["revision"],e["action"]) for e in history["events"]]==[(1,"created"),(2,"evidence_saved"),(3,"approved")]
    assert all(e["actor"]==owner for e in history["events"])
    with pytest.raises(PermissionError):
        service.audit_history(None,"a")
    engine.dispose()

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_fk import enable_foreign_keys
from app.gcie.diagnostic_service import DiagnosticService

def test_service_lifecycle(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"service.db"))
    enable_foreign_keys(engine)
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine)
    install_schema(engine)
    factory=sessionmaker(bind=engine)
    with factory.begin() as db:
        db.add(Student(id="s"))
    service=DiagnosticService(factory,"coach@example.test")
    owner="coach@example.test"
    for principal in (None,"student@example.test",""):
        with pytest.raises(PermissionError):
            service.create(principal,"a","s")
        with pytest.raises(PermissionError):
            service.read(principal,"a")
        with pytest.raises(PermissionError):
            service.save(principal,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
        with pytest.raises(PermissionError):
            service.approve_draft(principal,"a",1)
    assert service.create(owner,"a","s")["revision"]==1
    saved=service.save(owner,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
    assert saved["revision"]==2
    engine.dispose()
    assert service.read(owner,"a")==saved
    with pytest.raises(ValueError):
        service.save(owner,"a",1,"impact","impact","measured","test",{"club_speed_mph":90})
    assert service.read(owner,"a")==saved
    assert service.approve_draft(owner,"a",2)["status"]=="approved"
    with pytest.raises(ValueError):
        service.save(owner,"a",3,"impact","impact","measured","test",{"club_speed_mph":90})
    engine.dispose()

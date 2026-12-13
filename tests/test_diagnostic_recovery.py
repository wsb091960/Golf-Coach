import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_models import install_schema
from app.gcie.diagnostic_fk import enable_foreign_keys
from app.gcie.diagnostic_service import DiagnosticService

def test_recovery(tmp_path):
    engine=create_engine("sqlite:///"+str(tmp_path/"recovery.db"))
    enable_foreign_keys(engine)
    for model in (Student,CoachingSession,SessionLesson):
        model.__table__.create(engine)
    install_schema(engine)
    factory=sessionmaker(bind=engine)
    with factory.begin() as db:
        db.add_all([Student(id="s"),Student(id="other")])
    owner="coach@example.test"
    service=DiagnosticService(factory,owner)
    service.create(owner,"a","s")
    service.create(owner,"b","other")
    service.save(owner,"a",1,"impact","impact","measured","test",{"club_speed_mph":80})
    service.save(owner,"a",2,"impact","impact","measured","test",{"club_speed_mph":85})
    service.save(owner,"a",3,"goal","intake","reported","test",{"goal":"Contact"})
    engine.dispose()
    assert [r["id"] for r in service.list_drafts(owner,"s")]==["a"]
    recovered=service.recover(owner,"a")
    assert recovered["revision"]==4
    assert recovered["editable"]
    assert len(recovered["evidence"])==3
    assert len(recovered["current_evidence"])==2
    assert recovered["current_evidence"][0]["payload"]["club_speed_mph"]==85
    assert recovered["evidence"][0]["payload"]["club_speed_mph"]==80
    with pytest.raises(PermissionError):
        service.recover(None,"a")
    with pytest.raises(PermissionError):
        service.list_drafts(None,"s")
    with pytest.raises(ValueError):
        service.save(owner,"a",2,"impact","impact","measured","test",{"club_speed_mph":90})
    assert service.recover(owner,"a")==recovered
    service.approve_draft(owner,"a",4)
    assert service.list_drafts(owner,"s")==[]
    assert not service.recover(owner,"a")["editable"]
    engine.dispose()

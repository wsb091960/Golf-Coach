import sqlite3
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.models import Student, CoachingSession
from app.gcie.generated_models import SessionLesson
from app.gcie.diagnostic_preflight import rehearse

def test_copy_rehearsal(tmp_path):
    source=tmp_path/"source.db"
    dest=tmp_path/"copy.db"
    engine=create_engine("sqlite:///"+str(source))
    Student.__table__.create(engine)
    CoachingSession.__table__.create(engine)
    SessionLesson.__table__.create(engine)
    with Session(engine) as db:
        db.add(Student(id="existing"))
        db.commit()
    engine.dispose()
    original=source.read_bytes()
    result=rehearse(source,dest)
    assert len(result["added_tables"])==4
    assert source.read_bytes()==original
    with sqlite3.connect(dest) as db:
        assert db.execute("select id from students").fetchall()==[("existing",)]
    with pytest.raises(FileExistsError):
        rehearse(source,dest)
    with pytest.raises(ValueError):
        rehearse(source,source)

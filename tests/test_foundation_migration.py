"""Disposable integration schema only; no live data or runtime route activation."""
import sqlite3
from contextlib import closing
import pytest
from sqlalchemy import create_engine, Table, Column, String
from app.database import Base
import importlib.util
from pathlib import Path
if "gcie_coaching_cases" not in Base.metadata.tables and (Path(__file__).parent/"baseline"/"models.py").exists():
    spec=importlib.util.spec_from_file_location("app.gcie.models",Path(__file__).parent/"baseline"/"models.py")
    import sys
    mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)
else:
    from app import models as host_models
    from app.gcie import models
from app.gcie import foundation_migration as m

@pytest.fixture
def legacy(tmp_path):
    path=tmp_path/'legacy.db'
    for name in ('students','sessions'):
        if name not in Base.metadata.tables:
            Table(name, Base.metadata, Column('id',String,primary_key=True))
    with closing(sqlite3.connect(path)) as db:
        for name in ('students','sessions','gcie_knowledge_sources','gcie_knowledge_entries','gcie_coaching_cases'):
            db.execute(f'CREATE TABLE {name} (id TEXT PRIMARY KEY)')
            db.execute(f'INSERT INTO {name} VALUES (?)',('legacy',))
        db.commit()
    return path,tmp_path/'backup.db'

def snapshot(path):
    with closing(sqlite3.connect(path)) as db:
        return {name: db.execute(f'SELECT * FROM "{name}"').fetchall() for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}

def test_migrate_restore_and_reopen(legacy,tmp_path):
    path,backup=legacy; before=snapshot(path)
    assert m.migrate(path,backup)=='installed'
    after=snapshot(path)
    assert set(after)-set(before)=={t.name for t in m.TABLES}
    assert all(after[k]==v for k,v in before.items())
    assert snapshot(backup)==before
    restored=tmp_path/'restored.db'; m.restore_to_new_file(backup,restored)
    assert snapshot(restored)==before
    assert m.migrate(path,tmp_path/'unused.db')=='already_installed'
    assert not (tmp_path/'unused.db').exists()
    with pytest.raises(FileExistsError): m.restore_to_new_file(backup,restored)

def test_fk_every_new_connection(legacy):
    path,backup=legacy;m.migrate(path,backup)
    engine=create_engine('sqlite:///'+str(path));m.enable_sqlite_foreign_keys(engine)
    for _ in range(3):
        with engine.connect() as c:
            assert c.exec_driver_sql('PRAGMA foreign_keys').scalar()==1
            with pytest.raises(Exception,match='FOREIGN KEY constraint failed'):
                # minimal separate child table tests connection enforcement
                c.exec_driver_sql('CREATE TABLE IF NOT EXISTS child (id TEXT REFERENCES students(id))')
                c.exec_driver_sql("INSERT INTO child VALUES ('missing')")
        engine.dispose()

def test_partial_schema_refused(legacy):
    path,backup=legacy
    with sqlite3.connect(path) as db:db.execute('CREATE TABLE gcie_research_reports (id TEXT PRIMARY KEY)')
    before=snapshot(path)
    with pytest.raises(RuntimeError,match='divergent'):m.migrate(path,backup)
    assert snapshot(path)==before and not backup.exists()

def test_failure_rolls_back(legacy,monkeypatch):
    path,backup=legacy;before=snapshot(path);original=m._ddl
    def broken():
        yield from original();yield 'bad','CREATE INVALID SQL'
    monkeypatch.setattr(m,'_ddl',broken)
    with pytest.raises(Exception):m.migrate(path,backup)
    assert snapshot(path)==before and snapshot(backup)==before

def test_legacy_fk_violation_refused(legacy):
    path,backup=legacy
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE orphan (id TEXT REFERENCES students(id))');db.execute("INSERT INTO orphan VALUES ('missing')")
    with pytest.raises(RuntimeError,match='foreign key violations'):m.migrate(path,backup)
    assert not backup.exists()

def test_startup_preflight_and_persistent_row(legacy):
    from datetime import date
    from sqlalchemy.orm import Session
    from app.gcie.research_archive import archive_report
    path,backup=legacy
    engine=create_engine('sqlite:///'+str(path));m.enable_sqlite_foreign_keys(engine)
    with pytest.raises(RuntimeError,match='migration must be verified'):m.verify_foundation(engine)
    engine.dispose();m.migrate(path,backup)
    m.verify_foundation(engine)
    with Session(engine) as db:
        report,_=archive_report(db,category='biomechanics',edition_date=date(2026,12,4),title='Synthetic',body_markdown='Synthetic research fixture',sources=[],origin='manual');db.commit();rid=report.id
    engine.dispose()
    m.verify_foundation(engine)
    with Session(engine) as db:
        assert db.get(m.research_archive.ResearchReport,rid).title=='Synthetic'
    engine.dispose()

def test_gate_is_off_by_default_and_refuses_wrong_service(monkeypatch):
    from app.gcie.foundation_gate import foundation_enabled,require_dev_file
    monkeypatch.delenv('GCIE_FOUNDATION_DEV',raising=False)
    assert not foundation_enabled()
    monkeypatch.setenv('GCIE_FOUNDATION_DEV','1');monkeypatch.setenv('RENDER_SERVICE_NAME','Golf-Coach')
    with pytest.raises(RuntimeError,match='development-only'):foundation_enabled()
    monkeypatch.setenv('RENDER_SERVICE_NAME','golf-coach-pr31-r2-dev')
    assert foundation_enabled()
    with pytest.raises(RuntimeError,match='isolated'):require_dev_file('/var/data/golf_coach.db')

def test_new_table_fk_and_unique_constraints(legacy):
    from datetime import date
    from sqlalchemy.orm import Session
    from sqlalchemy.exc import IntegrityError
    path,backup=legacy;m.migrate(path,backup)
    engine=create_engine('sqlite:///'+str(path));m.enable_sqlite_foreign_keys(engine)
    Event=m.research_ingestion.IngestionEvent
    def event(report):
        return Event(feed='biomechanics',event_id='same',report_id=report,payload_sha256='0'*64,mode='manual',result='created')
    with Session(engine) as db:
        db.add(event('missing'))
        with pytest.raises(IntegrityError,match='FOREIGN KEY'):db.commit()
        db.rollback()
        report,_=m.research_archive.archive_report(db,category='biomechanics',edition_date=date(2026,12,4),title='Synthetic',body_markdown='Fixture',sources=[],origin='manual')
        db.flush();rid=report.id;db.add(event(rid));db.commit()
        db.add(event(rid))
        with pytest.raises(IntegrityError,match='UNIQUE'):db.commit()
        db.rollback();db.delete(db.get(m.research_archive.ResearchReport,rid))
        with pytest.raises(IntegrityError,match='FOREIGN KEY'):db.commit()
    engine.dispose()

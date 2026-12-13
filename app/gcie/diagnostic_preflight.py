"""Rehearse additive diagnostic migration on a new SQLite copy only."""
import sqlite3
import os
from contextlib import closing
from pathlib import Path
from sqlalchemy import create_engine, inspect
from app.gcie.diagnostic_fk import enable_foreign_keys, verify_foreign_keys
from app.gcie.diagnostic_models import install_schema

def rehearse(source, destination):
    source=Path(source).resolve()
    destination=Path(destination).resolve()
    if not source.is_file() or source==destination:
        raise ValueError("Existing source and distinct destination required")
    secure_backup(source,destination)
    engine=create_engine("sqlite:///"+str(destination))
    try:
        enable_foreign_keys(engine)
        verify_foreign_keys(engine)
        with engine.connect() as conn:
            if conn.exec_driver_sql("PRAGMA integrity_check").scalar()!="ok":
                raise RuntimeError("Integrity check failed")
        before=set(inspect(engine).get_table_names())
        if not {"students","sessions","gcie_session_lessons"}<=before:
            raise RuntimeError("Required existing tables missing")
        install_schema(engine)
        if "intake_lessons" in before:
            from app.gcie.diagnostic_online import install_online_schema
            install_online_schema(engine)
        verify_foreign_keys(engine)
        after=set(inspect(engine).get_table_names())
        if not before<=after:
            raise RuntimeError("Existing table missing")
        return {"existing_tables":sorted(before),"added_tables":sorted(after-before)}
    finally:
        engine.dispose()


def secure_backup(source,destination):
    """Create a separate private SQLite online backup; never overwrite."""
    source=Path(source).resolve()
    destination=Path(destination).absolute()
    if not source.is_file() or source==destination.resolve():
        raise ValueError("Existing source and distinct destination required")
    fd=os.open(destination,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
    os.close(fd)
    try:
        with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True)) as src:
            with closing(sqlite3.connect(destination)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA integrity_check").fetchall()!=[("ok",)]:
                    raise RuntimeError("Backup integrity check failed")
    except BaseException:
        destination.unlink(missing_ok=True)
        raise
    return destination

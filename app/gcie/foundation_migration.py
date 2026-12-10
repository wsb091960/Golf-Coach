"""Explicit, offline SQLite migration for the nine GCIE foundation tables.

No routes or automatic startup migration. Call only with an isolated development
file, while all application writers are stopped. Never restore over a live file.
"""
from contextlib import closing
from pathlib import Path
import os
import sqlite3
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateTable, CreateIndex
from sqlalchemy.dialects.sqlite import dialect
from .foundation_gate import enable_sqlite_foreign_keys
from . import research_archive, research_ingestion, research_review, api_capture, outcome_tracking

TABLES = (
    research_archive.ResearchReport.__table__, research_ingestion.IngestionEvent.__table__,
    research_review.ResearchFinding.__table__, research_review.FindingProvenance.__table__,
    api_capture.ApiTransaction.__table__, outcome_tracking.Intervention.__table__,
    outcome_tracking.SwingGroup.__table__, outcome_tracking.OutcomeComparison.__table__,
    outcome_tracking.OutcomeReview.__table__,
)


def _check(db):
    if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
        raise RuntimeError('Database integrity check failed')
    if db.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise RuntimeError('Existing foreign key violations; migration refused')


def _ddl():
    d = dialect()
    for table in TABLES:
        yield table.name, str(CreateTable(table).compile(dialect=d)).strip()
        for index in sorted(table.indexes, key=lambda i: i.name):
            yield index.name, str(CreateIndex(index).compile(dialect=d)).strip()


def verify_foundation(engine):
    """Read-only preflight before host create_all; no implicit schema migration."""
    with engine.connect() as conn:
        db = conn.connection.driver_connection
        if db.execute('PRAGMA foreign_keys').fetchone() != (1,):
            raise RuntimeError('Foreign keys unavailable')
        _check(db)
        existing = dict(db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL"))
        normalize = lambda s: ' '.join(s.split())
        if any(k not in existing or normalize(existing[k]) != normalize(v) for k,v in _ddl()):
            raise RuntimeError('GCIE foundation migration must be verified before startup')


def _private_new(path):
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    os.close(fd)


def _copy(source, target):
    _private_new(target)
    try:
        with closing(sqlite3.connect(source.as_uri()+'?mode=ro', uri=True)) as src, closing(sqlite3.connect(target)) as dst:
            src.backup(dst)
            _check(dst)
    except BaseException:
        target.unlink(missing_ok=True)
        raise


def migrate(database, backup):
    """Offline only. Atomic additive DDL, verified backup, fail closed on drift."""
    database = Path(database).resolve(strict=True)
    backup = Path(backup).absolute()
    if not database.is_file() or backup.exists() or database == backup.resolve():
        raise ValueError('Existing database and unused backup path required')
    engine = create_engine('sqlite:///'+str(database))
    enable_sqlite_foreign_keys(engine)
    try:
        with engine.connect() as conn:
            conn.exec_driver_sql('BEGIN IMMEDIATE')
            db = conn.connection.driver_connection
            _check(db)
            existing = {r[0]: r[1] for r in db.execute("SELECT name,sql FROM sqlite_master WHERE sql IS NOT NULL")}
            required = {fk.column.table.name for t in TABLES for fk in t.foreign_keys} - {t.name for t in TABLES}
            if not required.issubset(existing):
                raise RuntimeError('Required legacy tables absent')
            ddl = dict(_ddl())
            present = set(ddl) & set(existing)
            normalize = lambda s: ' '.join(s.split())
            if present:
                if present != set(ddl) or any(normalize(existing[k]) != normalize(v) for k,v in ddl.items()):
                    raise RuntimeError('Partial or divergent foundation schema; migration refused')
                conn.rollback()
                return 'already_installed'
            # Separate read-only connection sees the pre-migration snapshot under the writer lock.
            _copy(database, backup)
            for statement in ddl.values():
                conn.exec_driver_sql(statement)
            _check(db)
            conn.commit()
            return 'installed'
    finally:
        engine.dispose()


def restore_to_new_file(backup, destination):
    """Verify a backup by restoring to an unused file; never replace a running DB."""
    _copy(Path(backup).resolve(strict=True), Path(destination).absolute())

"""Fail-closed, opt-in development gate; independent of ORM model imports."""
import os
from pathlib import Path
from sqlalchemy import event

DEV_DIR = Path('/opt/render/project/src/app/data')
DEV_DB = DEV_DIR / 'golf_coach.db'


def foundation_enabled():
    if os.getenv('GCIE_FOUNDATION_DEV') != '1':
        return False
    if os.getenv('RENDER_SERVICE_NAME') != 'golf-coach-pr31-r2-dev':
        raise RuntimeError('GCIE foundation is development-only')
    return True


def require_dev_file(path):
    if not foundation_enabled() or path is None or Path(path).resolve() != DEV_DB:
        raise RuntimeError('GCIE requires the isolated development database')
    if not DEV_DB.is_file() or not os.path.ismount(DEV_DIR):
        raise RuntimeError('GCIE requires the existing persistent development disk')


def enable_sqlite_foreign_keys(engine):
    """Install before the first connection is opened, not on a shared live pool."""
    if engine.dialect.name != 'sqlite':
        raise ValueError('SQLite required')
    @event.listens_for(engine, 'connect')
    def fk(dbapi_connection, _):
        dbapi_connection.execute('PRAGMA foreign_keys=ON')
        if dbapi_connection.execute('PRAGMA foreign_keys').fetchone() != (1,):
            raise RuntimeError('Foreign keys unavailable')

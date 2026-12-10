"""Exercise actual app.database wiring in subprocesses with only disposable paths."""
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import pytest

ROOT = Path(__file__).resolve().parents[1]
CHILD = r'''
import sys
from pathlib import Path
from sqlalchemy.exc import IntegrityError
from app.gcie import foundation_gate as gate
scenario = sys.argv[1]
# Substitute a disposable path and mount detector, not a real Render disk.
gate.DEV_DB = Path(sys.argv[2]).resolve()
gate.DEV_DIR = gate.DEV_DB.parent
gate.os.path.ismount = lambda path: path == gate.DEV_DIR and scenario != 'missing_disk'
if scenario in ('wrong_service', 'missing_disk'):
    try:
        from app import database
    except RuntimeError as error:
        assert ('development-only' if scenario=='wrong_service' else 'existing persistent') in str(error)
    else:
        raise AssertionError('Unsafe startup accepted')
else:
    from app import database
    assert database.DATABASE_PATH.resolve() == gate.DEV_DB
    assert database.GCIE_FOUNDATION_ENABLED is (scenario=='enabled')
    for _ in range(3):
        with database.engine.connect() as conn:
            if scenario=='enabled':
                assert conn.exec_driver_sql('PRAGMA foreign_keys').scalar()==1
                try:
                    conn.exec_driver_sql("INSERT INTO child VALUES ('missing')")
                except IntegrityError:
                    conn.rollback()
                else:
                    raise AssertionError('Foreign key not enforced')
            else:
                assert conn.exec_driver_sql('SELECT COUNT(*) FROM parent').scalar()==1
        database.engine.dispose()
'''


@pytest.mark.parametrize('scenario', ['disabled', 'wrong_service', 'missing_disk', 'enabled'])
def test_host_database_gate(tmp_path, scenario):
    path=tmp_path/'legacy.db'
    with sqlite3.connect(path) as db:
        db.execute('CREATE TABLE parent (id TEXT PRIMARY KEY)')
        db.execute("INSERT INTO parent VALUES ('preserved')")
        db.execute('CREATE TABLE child (parent_id TEXT REFERENCES parent(id))')
    env=dict(os.environ, PYTHONPATH=str(ROOT), DATABASE_URL='sqlite:///'+str(path),
             WSBCO_DATA_DIR=str(tmp_path), RENDER_SERVICE_NAME='Golf-Coach' if scenario=='wrong_service' else 'golf-coach-pr31-r2-dev',
             GCIE_FOUNDATION_DEV='0' if scenario=='disabled' else '1')
    result=subprocess.run([sys.executable,'-c',CHILD,scenario,str(path)], cwd=ROOT,
                          env=env,capture_output=True,text=True,timeout=20)
    assert result.returncode==0, result.stderr
    with sqlite3.connect(path) as db:
        assert db.execute('SELECT * FROM parent').fetchall()==[('preserved',)]
        assert db.execute('SELECT COUNT(*) FROM child').fetchone()==(0,)

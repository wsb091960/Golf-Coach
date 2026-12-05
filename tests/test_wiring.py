import sqlite3
from contextlib import closing
from fastapi import FastAPI
from app.intake.wiring import install_lifecycle, invitation_issued


def test_registration_invitation_submission(tmp_path):
    path = tmp_path / 'intake.db'
    with closing(sqlite3.connect(path)) as db:
        db.execute('CREATE TABLE intake_lessons(id TEXT PRIMARY KEY, session_id TEXT, submitted INTEGER NOT NULL)')
        db.commit()
    install_lifecycle(FastAPI(), path, 'https://dev.example')
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO intake_lessons VALUES('a','s',0)")
        db.commit()
    invitation_issued(path, 'a')
    invitation_issued(path, 'a')
    with closing(sqlite3.connect(path)) as db:
        assert db.execute('SELECT status FROM intake_lifecycle').fetchone()[0] == 'awaiting_video'
        db.execute('UPDATE intake_lessons SET submitted=1')
        db.commit()
        assert db.execute('SELECT status FROM intake_lifecycle').fetchone()[0] == 'video_received'

"""Durable queue foundation; no worker or HTTP exposure in this stage."""
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

class VideoQueue:
    def __init__(self, path):
        self.path = Path(path)

    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS video_jobs (
                id TEXT PRIMARY KEY, video_id TEXT NOT NULL,
                student_id TEXT NOT NULL, session_id TEXT NOT NULL,
                revision TEXT NOT NULL, status TEXT NOT NULL,
                attempts INTEGER NOT NULL DEFAULT 0,
                available REAL NOT NULL, lease_until REAL, token TEXT,
                UNIQUE(video_id, revision))""")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def enqueue(self, video_id, student_id, session_id, revision):
        # Caller must validate ownership and original media before enqueue.
        if not all(isinstance(x, str) and x.strip() for x in
                   (video_id, student_id, session_id, revision)):
            raise ValueError("Missing job identity")
        with self.transaction() as db:
            db.execute("""INSERT OR IGNORE INTO video_jobs
                (id,video_id,student_id,session_id,revision,status,available)
                VALUES (?,?,?,?,?,'queued',?)""",
                (uuid.uuid4().hex,video_id,student_id,session_id,revision,time.time()))
            row = db.execute("SELECT * FROM video_jobs WHERE video_id=? AND revision=?",
                             (video_id,revision)).fetchone()
            if (row["student_id"],row["session_id"]) != (student_id,session_id):
                raise ValueError("Job association mismatch")
            return dict(row)

    def claim(self, lease_seconds=300):
        if lease_seconds <= 0:
            raise ValueError("Invalid lease")
        now = time.time()
        with self.transaction() as db:
            db.execute("""UPDATE video_jobs SET
                status=CASE WHEN attempts>=3 THEN 'failed' ELSE 'queued' END,
                token=NULL,lease_until=NULL WHERE status='processing' AND lease_until<=?""",(now,))
            if db.execute("SELECT 1 FROM video_jobs WHERE status='processing'").fetchone():
                return None
            row = db.execute("""SELECT id FROM video_jobs WHERE status='queued'
                AND available<=? ORDER BY available,id LIMIT 1""",(now,)).fetchone()
            if row is None:
                return None
            db.execute("""UPDATE video_jobs SET status='processing',attempts=attempts+1,
                token=?,lease_until=? WHERE id=?""",(uuid.uuid4().hex,now+lease_seconds,row["id"]))
            return dict(db.execute("SELECT * FROM video_jobs WHERE id=?",(row["id"],)).fetchone())

    def finish(self, job_id, token, success):
        now = time.time()
        with self.transaction() as db:
            row = db.execute("""SELECT * FROM video_jobs WHERE id=? AND token=?
                AND status='processing' AND lease_until>?""",(job_id,token,now)).fetchone()
            if row is None:
                return False
            status = 'processed' if success else ('failed' if row['attempts']>=3 else 'queued')
            db.execute("""UPDATE video_jobs SET status=?,available=?,token=NULL,
                lease_until=NULL WHERE id=?""",(status,now if success else now+30*row['attempts'],job_id))
            return True

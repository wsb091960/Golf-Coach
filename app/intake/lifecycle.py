"""Transactional SQLite lifecycle for existing intake lessons."""
import sqlite3

STATES = ('registered', 'awaiting_video', 'video_received', 'under_review', 'completed')


def migrate(db):
    """Run at startup, before accepting intake requests; preserve existing rows."""
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('''CREATE TABLE IF NOT EXISTS intake_lifecycle (
            lesson TEXT PRIMARY KEY REFERENCES intake_lessons(id) ON DELETE CASCADE,
            status TEXT NOT NULL CHECK(status IN ('registered','awaiting_video','video_received','under_review','completed')),
            updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)''')
        db.execute('''INSERT OR IGNORE INTO intake_lifecycle(lesson,status)
            SELECT id, CASE WHEN submitted THEN 'video_received' ELSE 'registered' END FROM intake_lessons''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS intake_lifecycle_insert AFTER INSERT ON intake_lessons
            BEGIN INSERT INTO intake_lifecycle(lesson,status) VALUES(NEW.id, CASE WHEN NEW.submitted THEN 'video_received' ELSE 'registered' END); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS intake_lifecycle_submit AFTER UPDATE OF submitted ON intake_lessons
            WHEN NEW.submitted=1 AND OLD.submitted=0 BEGIN
            UPDATE intake_lifecycle SET status='video_received',updated_at=CURRENT_TIMESTAMP
            WHERE lesson=NEW.id AND status IN ('registered','awaiting_video'); END''')
        db.execute('''CREATE TRIGGER IF NOT EXISTS intake_lifecycle_delete AFTER DELETE ON intake_lessons
            BEGIN DELETE FROM intake_lifecycle WHERE lesson=OLD.id; END''')


def transition(db, lesson, target, actor):
    """Caller supplies trusted actor, never a value from the guest request."""
    allowed = {('service','awaiting_video'): 'registered', ('coach','under_review'): 'video_received', ('coach','completed'): 'under_review'}
    previous = allowed.get((actor,target))
    if previous is None:
        raise PermissionError('Transition denied')
    with db:
        db.execute('BEGIN IMMEDIATE')
        row = db.execute('SELECT status FROM intake_lifecycle WHERE lesson=?',(lesson,)).fetchone()
        if row is None:
            raise LookupError('Unknown lesson')
        if row[0] == target:
            return target
        if row[0] != previous:
            raise ValueError('Invalid transition')
        db.execute('UPDATE intake_lifecycle SET status=?,updated_at=CURRENT_TIMESTAMP WHERE lesson=?',(target,lesson))
    return target

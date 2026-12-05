"""Integration helpers for the existing development intake portal."""
import sqlite3
from contextlib import closing
from .coach_queue import install_queue
from .lifecycle import transition


def install_lifecycle(app, database_path, origin):
    install_queue(app, database_path, origin)


def invitation_issued(database_path, lesson):
    with closing(sqlite3.connect(str(database_path), timeout=15)) as db:
        transition(db, lesson, 'awaiting_video', 'service')

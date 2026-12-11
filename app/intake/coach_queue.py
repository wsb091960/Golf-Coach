"""Owner-only intake queue; uses existing coaching sessions and lifecycle."""
import sqlite3
from contextlib import closing
from html import escape
from urllib.parse import quote
from uuid import uuid4
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from .lifecycle import migrate, transition
from app.routers.auth import public_origin, same_origin_mutation


def install_queue(app, database_path, owner_origin):
    def connect():
        db = sqlite3.connect(str(database_path), timeout=15)
        db.execute('PRAGMA foreign_keys=ON')
        return db
    with closing(connect()) as db:
        migrate(db)

    def authorize(request, mutation=False):
        if not getattr(request.state, 'golf_owner', None):
            raise HTTPException(401, 'Owner sign-in required')
        if mutation and (public_origin() != owner_origin or not same_origin_mutation(request)):
            raise HTTPException(403, 'Origin rejected')

    @app.get('/coach/intake', response_class=HTMLResponse)
    def queue(request: Request):
        authorize(request)
        with closing(connect()) as db:
            rows = db.execute('''SELECT i.id,i.session_id,l.status,l.updated_at,s.name,st.first_name,st.last_name
                FROM intake_lessons i JOIN intake_lifecycle l ON l.lesson=i.id
                JOIN sessions s ON s.id=i.session_id JOIN students st ON st.id=s.student_id
                ORDER BY l.updated_at DESC''').fetchall()
            students = db.execute("SELECT id, first_name, last_name FROM students ORDER BY last_name, first_name").fetchall()
            analysis = {}
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='swing_analyses'").fetchone():
                for ref, aid in db.execute("""SELECT i.id, a.id FROM intake_lessons i
                    JOIN intake_clips c ON c.lesson=i.id JOIN sessions s ON s.id=i.session_id
                    JOIN swing_analyses a ON a.original_video_id=c.video AND a.session_id=i.session_id
                    AND a.student_id=s.student_id WHERE i.submitted=1 ORDER BY c.slot DESC"""):
                    analysis[ref] = aid
        body = ['<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Incoming lessons</title><style>body{font:17px/1.5 system-ui;color:#153d31;background:#f4f7f4;max-width:56rem;margin:5vh auto;padding:1rem}ul{padding:0}li{list-style:none;background:white;border:1px solid #cedbd1;padding:1rem;margin:1rem 0;border-radius:12px}a{color:#14543f}button{background:#15553f;color:white;border:0;padding:.7rem 1rem;border-radius:6px;font-size:1rem;margin-top:.6rem}</style><h1>Incoming video lessons</h1><a href="/dashboard">Dashboard</a><ul>']
        if students:
            options = ''.join(f'<option value="{escape(str(sid), quote=True)}">{escape(str(first or "") + " " + str(last or ""))}</option>' for sid, first, last in students)
            body.append(f'<form method="post" action="/coach/video-lessons/create"><label>Student <select name="student_id">{options}</select></label><input type="hidden" name="request_id" value="{uuid4()}"><button>Create video lesson</button></form>')
        for lesson, session, status, updated, name, first, last in rows:
            session_url = '/sessions/' + quote(str(session), safe='')
            body.append(f'<li id="lesson-{escape(str(lesson), quote=True)}"><a href="{escape(session_url, quote=True)}">{escape(str(first or "") + " " + str(last or ""))}: {escape(str(name or "Video lesson"))}</a> — {escape(status.replace("_", " ").title())} — {escape(updated)}')
            if status in {"registered", "awaiting_video"}:
                body.append(f'<form method="post" action="/coach/video-lessons/{quote(str(lesson), safe="")}/invitation"><input type="hidden" name="request_id" value="{uuid4()}"><button name="action" value="generate">Generate or copy invitation</button> <button name="action" value="renew">Renew</button> <button name="action" value="revoke">Revoke</button></form>')
            if lesson in analysis:
                body.append(f' <a href="/swing-analysis/{quote(analysis[lesson],safe="")}/coaching">Open swing analysis</a>')
            target = {'video_received':'under_review','under_review':'completed'}.get(status)
            if target:
                url = '/coach/intake/' + quote(str(lesson), safe='') + '/' + target
                label = 'Begin review' if target == 'under_review' else 'Complete lesson'
                body.append(f'<form method="post" action="{escape(url, quote=True)}"><button>{label}</button></form>')
            body.append('</li>')
        return HTMLResponse(''.join(body) + '</ul></html>', headers={'Cache-Control':'no-store'})

    @app.post('/coach/intake/{lesson}/{target}')
    def change(request: Request, lesson: str, target: str):
        authorize(request, True)
        try:
            with closing(connect()) as db:
                transition(db, lesson, target, 'coach')
        except PermissionError:
            raise HTTPException(403, 'Transition denied')
        except LookupError:
            raise HTTPException(404, 'Lesson not found')
        except ValueError:
            raise HTTPException(409, 'Invalid transition')
        return RedirectResponse('/coach/intake', status_code=303)

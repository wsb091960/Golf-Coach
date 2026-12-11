import os, sqlite3, tempfile, unittest
from unittest.mock import patch
from pathlib import Path
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from app.intake.coach_queue import install_queue

class QueueTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {'GOLF_PUBLIC_URL': 'https://dev.example'})
        env.start(); self.addCleanup(env.stop)
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name)/'test.db'
        from contextlib import closing
        with closing(sqlite3.connect(p)) as db:
            db.execute('CREATE TABLE intake_lessons(id TEXT PRIMARY KEY, session_id TEXT, submitted BOOLEAN)')
            db.execute("INSERT INTO intake_lessons VALUES('lesson','session',1)")
            db.execute('CREATE TABLE students(id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT)')
            db.execute('CREATE TABLE sessions(id TEXT PRIMARY KEY, student_id TEXT, name TEXT)')
            db.execute("INSERT INTO students VALUES('student','Test','Golfer')")
            db.execute("INSERT INTO sessions VALUES('session','student','Video lesson')")
            db.commit()
        app=FastAPI()
        @app.middleware('http')
        async def mock_auth(request: Request, call_next):
            request.state.golf_owner='owner' if request.headers.get('x-test-owner')=='yes' else None
            return await call_next(request)
        install_queue(app,p,'https://dev.example')
        self.client=TestClient(app); self.headers={'x-test-owner':'yes','origin':'https://dev.example'}
    def test_private(self):
        self.assertEqual(self.client.get('/coach/intake').status_code,401)
        self.assertEqual(self.client.post('/coach/intake/lesson/under_review').status_code,401)
    def test_origin(self):
        self.assertEqual(self.client.post('/coach/intake/lesson/under_review',headers={'x-test-owner':'yes'}).status_code,403)
    def test_configured_origin_mismatch_fails_closed(self):
        with patch.dict(os.environ, {'GOLF_PUBLIC_URL': 'https://wrong.example'}):
            self.assertEqual(self.client.post('/coach/intake/lesson/under_review', headers=self.headers).status_code, 403)
    def test_browser_same_origin(self):
        headers = {'x-test-owner': 'yes', 'origin': 'null', 'sec-fetch-site': 'same-origin'}
        self.assertEqual(self.client.post('/coach/intake/lesson/under_review', headers={**headers, 'sec-fetch-site': 'same-site'}).status_code, 403)
        self.assertEqual(self.client.post('/coach/intake/lesson/under_review', headers=headers, follow_redirects=False).status_code, 303)
    def test_sequence(self):
        self.assertIn('/sessions/session',self.client.get('/coach/intake',headers=self.headers).text)
        self.assertIn('Test Golfer',self.client.get('/coach/intake',headers=self.headers).text)
        self.assertEqual(self.client.post('/coach/intake/lesson/completed',headers=self.headers).status_code,409)
        for target in ('under_review','completed'):
            self.assertEqual(self.client.post('/coach/intake/lesson/'+target,headers=self.headers,follow_redirects=False).status_code,303)
        self.assertIn('Completed',self.client.get('/coach/intake',headers=self.headers).text)
    def test_forbidden(self):
        self.assertEqual(self.client.post('/coach/intake/lesson/awaiting_video',headers=self.headers).status_code,403)
        self.assertEqual(self.client.post('/coach/intake/missing/under_review',headers=self.headers).status_code,404)

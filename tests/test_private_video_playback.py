import hashlib
import io
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import CoachingSession, SessionVideo, Student
from app.routers import auth, sessions, videos
from app.services.media_storage import MediaStore


class MissingObject(Exception):
    response = {"Error": {"Code": "NoSuchKey"}}


class FakeR2:
    def __init__(self):
        self.items = {}
        self.deleted = []
        self.fail_delete = False

    def head_object(self, Bucket, Key):
        if Key not in self.items:
            raise MissingObject()
        body, content_type = self.items[Key]
        return {"ContentLength": len(body), "ContentType": content_type}

    def get_object(self, Bucket, Key, Range=None):
        body, _ = self.items[Key]
        if Range:
            first, last = Range.removeprefix("bytes=").split("-")
            body = body[int(first):int(last) + 1]
        return {"Body": io.BytesIO(body)}

    def delete_object(self, Bucket, Key):
        if self.fail_delete:
            raise OSError("provider unavailable")
        self.deleted.append(Key)
        self.items.pop(Key, None)


class PrivateVideoPlaybackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {
            "MEDIA_STORAGE_BACKEND": "r2",
            "R2_BUCKET": "private-test",
            "R2_PREFIX": "golf-coach",
            "GOLF_OWNER_EMAIL": "coach@example.test",
            "GOLF_PUBLIC_URL": "https://testserver",
        })
        self.env.start()
        self.addCleanup(self.env.stop)

        self.engine = create_engine("sqlite:///" + str(Path(self.temp.name) / "media.db"),
                                    connect_args={"check_same_thread": False})
        self.addCleanup(self.engine.dispose)
        self.sessions_factory = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)

        self.remote = FakeR2()
        self.media = MediaStore("session_videos", Path(self.temp.name) / "media", self.remote)
        self.storage_patch = patch.object(videos, "VIDEO_STORAGE", self.media)
        self.storage_patch.start()
        self.addCleanup(self.storage_patch.stop)
        self.video_store_patch = patch("app.video_store.VIDEO_STORAGE", self.media)
        self.video_store_patch.start()
        self.addCleanup(self.video_store_patch.stop)

        self.token = "a" * 64
        with self.sessions_factory() as db:
            db.add(Student(id="student", first_name="Synthetic", last_name="Golfer"))
            db.add(CoachingSession(id="session", student_id="student"))
            db.add(SessionVideo(id="video", session_id="session", student_id="student",
                                title="Synthetic lesson video", video_type="original_swing",
                                original_filename="synthetic.mp4", stored_filename="synthetic.mp4",
                                content_type="video/mp4"))
            db.add(auth.GolfSession(token_hash=auth.digest(self.token),
                                    owner_email="coach@example.test",
                                    expires_at=auth.now_utc() + timedelta(hours=1)))
            db.commit()
        self.body = bytes(range(32))
        self.remote.items[self.media.key("synthetic.mp4")] = (self.body, "video/mp4")

        app = FastAPI()
        app.add_middleware(auth.GolfOwnerAuthMiddleware)
        app.include_router(sessions.router)
        app.include_router(videos.router)

        def isolated_db():
            with self.sessions_factory() as db:
                yield db

        app.dependency_overrides[get_db] = isolated_db
        self.auth_patch = patch.object(auth, "SessionLocal", self.sessions_factory)
        self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)
        self.client = TestClient(app, base_url="https://testserver", follow_redirects=False)
        self.addCleanup(self.client.close)
        self.client.cookies.set(auth.SESSION_COOKIE, self.token)

    def test_session_lesson_renders_private_video_review_controls(self):
        response = self.client.get("/sessions/session?tab=screenshots")
        self.assertEqual(response.status_code, 200, response.text[:500])
        self.assertIn('/sessions/session/videos/video/stream', response.text)
        self.assertIn('data-open-video', response.text)
        self.assertIn('Add Swing Video', response.text)
        self.assertIn('data-video-speed', response.text)
        self.assertIn('data-video-timeline', response.text)
        self.assertIn('data-video-fullscreen', response.text)
        self.assertIn('session_video_playback.js', response.text)

    def test_stream_requires_owner_login_and_supports_authenticated_range(self):
        self.client.cookies.clear()
        denied = self.client.get("/sessions/session/videos/video/stream", headers={"Range": "bytes=2-7"})
        self.assertEqual(denied.status_code, 401)
        denied_delete = self.client.post("/sessions/session/videos/video/delete",
                                         headers={"Origin": "https://testserver"})
        self.assertEqual(denied_delete.status_code, 401)
        self.assertEqual(self.remote.items[self.media.key("synthetic.mp4")][0], self.body)

        self.client.cookies.set(auth.SESSION_COOKIE, self.token)
        partial = self.client.get("/sessions/session/videos/video/stream", headers={"Range": "bytes=2-7"})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.content, self.body[2:8])
        self.assertEqual(partial.headers["content-range"], f"bytes 2-7/{len(self.body)}")
        self.assertEqual(partial.headers["accept-ranges"], "bytes")
        self.assertEqual(hashlib.sha256(partial.content).hexdigest(), hashlib.sha256(self.body[2:8]).hexdigest())

    def test_video_deletion_confirms_storage_cleanup_and_keeps_reference_on_error(self):
        self.remote.fail_delete = True
        response = self.client.post("/sessions/session/videos/video/delete",
                                    headers={"Origin": "https://testserver"})
        self.assertEqual(response.status_code, 503)
        with self.sessions_factory() as db:
            self.assertIsNotNone(db.get(SessionVideo, "video"))
        self.assertIn(self.media.key("synthetic.mp4"), self.remote.items)

        self.remote.fail_delete = False
        response = self.client.post("/sessions/session/videos/video/delete",
                                    headers={"Origin": "https://testserver"})
        self.assertEqual(response.status_code, 303)
        self.assertEqual(self.remote.deleted, [self.media.key("synthetic.mp4")])
        self.assertNotIn(self.media.key("synthetic.mp4"), self.remote.items)
        with self.sessions_factory() as db:
            self.assertIsNone(db.get(SessionVideo, "video"))

    def test_original_with_linked_analysis_cannot_be_deleted(self):
        key = self.media.key("synthetic.mp4")
        with self.sessions_factory() as db:
            db.add(SessionVideo(id="analysis", session_id="session", student_id="student",
                                video_type="onform_analysis", parent_video_id="video",
                                original_filename="analysis.mp4", stored_filename="analysis.mp4"))
            db.commit()
        self.remote.items[self.media.key("analysis.mp4")] = (self.body, "video/mp4")
        response = self.client.post("/sessions/session/videos/video/delete",
                                    headers={"Origin": "https://testserver"})
        self.assertEqual(response.status_code, 409)
        self.assertIn(key, self.remote.items)
        self.assertEqual(self.remote.deleted, [])


if __name__ == "__main__":
    unittest.main()

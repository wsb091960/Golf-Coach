import hashlib
import io
import json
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
from app.models import CoachingSession, SessionVideo, Student, SwingAnalysis
from app.routers import auth, videos
from app.services.media_storage import MediaStore
from app.swing_analysis_store import create_analysis


class MultipartFakeR2:
    def __init__(self):
        self.uploads = {}
        self.objects = {}

    def create_multipart_upload(self, **kw):
        self.uploads["upload-1"] = {"key": kw["Key"], "parts": {}, "metadata": kw["Metadata"],
                                    "content_type": kw["ContentType"]}
        return {"UploadId": "upload-1"}

    def generate_presigned_url(self, operation, Params, ExpiresIn, HttpMethod):
        return f"https://r2.test/{Params['Key']}?part={Params['PartNumber']}"

    def list_parts(self, Bucket, Key, UploadId, PartNumberMarker=0):
        upload = self.uploads[UploadId]
        return {"Parts": [{"PartNumber": number, "ETag": etag, "Size": len(data)}
                           for number, (etag, data) in sorted(upload["parts"].items())
                           if number > PartNumberMarker], "IsTruncated": False}

    def complete_multipart_upload(self, Bucket, Key, UploadId, MultipartUpload):
        upload = self.uploads.pop(UploadId)
        body = b"".join(upload["parts"][part["PartNumber"]][1]
                        for part in MultipartUpload["Parts"])
        self.objects[Key] = {"Body": body, "Metadata": upload["metadata"],
                             "ContentType": upload["content_type"]}

    def head_object(self, Bucket, Key):
        item = self.objects[Key]
        return {"ContentLength": len(item["Body"]), "Metadata": item["Metadata"], "ETag": '"object-etag"'}

    def get_object(self, Bucket, Key):
        return {"Body": io.BytesIO(self.objects[Key]["Body"])}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)

    def abort_multipart_upload(self, Bucket, Key, UploadId):
        self.uploads.pop(UploadId, None)


class R2MultipartRouteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.env = patch.dict(os.environ, {"MEDIA_STORAGE_BACKEND": "r2", "R2_BUCKET": "private",
                                           "R2_PREFIX": "golf-coach", "GOLF_OWNER_EMAIL": "coach@example.test",
                                           "GOLF_PUBLIC_URL": "https://testserver"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.remote = MultipartFakeR2()
        self.media = MediaStore("session_videos", Path(self.temp.name), self.remote)
        self.storage_patch = patch.object(videos, "VIDEO_STORAGE", self.media)
        self.storage_patch.start()
        self.addCleanup(self.storage_patch.stop)
        self.engine = create_engine("sqlite:///" + str(Path(self.temp.name) / "multipart.db"),
                                    connect_args={"check_same_thread": False})
        self.addCleanup(self.engine.dispose)
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        Base.metadata.create_all(self.engine)
        token = "a" * 64
        with self.sessions() as db:
            db.add(Student(id="student", first_name="Test", last_name="Golfer"))
            db.add(CoachingSession(id="session", student_id="student"))
            db.add(SessionVideo(id="original", session_id="session", student_id="student",
                                video_type="original_swing", stored_filename="original.mp4"))
            db.add(auth.GolfSession(token_hash=auth.digest(token), owner_email="coach@example.test",
                                    expires_at=auth.now_utc() + timedelta(hours=1)))
            db.commit()
            self.analysis_id = create_analysis(db, "original").id
        self.auth_patch = patch.object(auth, "SessionLocal", self.sessions)
        self.auth_patch.start()
        self.addCleanup(self.auth_patch.stop)
        app = FastAPI()
        app.add_middleware(auth.GolfOwnerAuthMiddleware)
        app.include_router(videos.router)

        def isolated_db():
            with self.sessions() as db:
                yield db

        app.dependency_overrides[get_db] = isolated_db
        self.client = TestClient(app, base_url="https://testserver")
        self.addCleanup(self.client.close)
        self.client.cookies.set(auth.SESSION_COOKIE, token)

    def test_authenticated_resumable_upload_reconciles_and_verifies(self):
        body = b"small synthetic video bytes"
        digest = hashlib.sha256(body).hexdigest()
        init = self.client.post("/sessions/session/videos/multipart/init", headers={"Origin": "https://testserver"}, json={
            "filename": "swing.mp4", "size": len(body), "content_type": "video/mp4",
            "video_type": "original_swing", "swing_analysis_id": self.analysis_id,
        })
        self.assertEqual(init.status_code, 200, init.text)
        setup = init.json()
        self.assertTrue(setup["enabled"])
        upload_id = setup["upload_session_id"]
        self.assertIn("part=1", self.client.post(
            f"/sessions/session/videos/multipart/{upload_id}/part/1/url",
            headers={"Origin": "https://testserver"}, json={"size": len(body)}
        ).json()["url"])

        self.remote.uploads["upload-1"]["parts"][1] = ('"part-etag"', body)
        record = self.client.post(f"/sessions/session/videos/multipart/{upload_id}/part/1/record",
                                  headers={"Origin": "https://testserver"}, json={"etag": '"part-etag"', "size": len(body), "sha256": digest})
        self.assertEqual(record.status_code, 200, record.text)
        resumed = self.client.post("/sessions/session/videos/multipart/init", headers={"Origin": "https://testserver"}, json={
            "filename": "swing.mp4", "size": len(body), "content_type": "video/mp4",
            "video_type": "original_swing", "swing_analysis_id": self.analysis_id,
            "upload_session_id": upload_id,
        })
        self.assertEqual(resumed.json()["parts"][0]["sha256"], digest)

        complete = self.client.post(f"/sessions/session/videos/multipart/{upload_id}/complete",
                                    headers={"Origin": "https://testserver"}, json={
            "parts": [{"part_number": 1, "etag": '"part-etag"', "sha256": digest}]
        })
        self.assertEqual(complete.status_code, 200, complete.text)
        self.assertEqual(complete.json()["sha256"], digest)
        self.assertEqual(len(self.remote.objects), 1)

    def test_upload_session_is_bound_to_its_authorized_coaching_session(self):
        init = self.client.post("/sessions/session/videos/multipart/init", headers={"Origin": "https://testserver"}, json={
            "filename": "swing.mp4", "size": 4, "content_type": "video/mp4",
        })
        upload_id = init.json()["upload_session_id"]
        response = self.client.post(f"/sessions/another-session/videos/multipart/{upload_id}/part/1/url",
                                    headers={"Origin": "https://testserver"}, json={"size": 4})
        self.assertEqual(response.status_code, 404)

    def test_local_backend_keeps_existing_chunked_upload_path(self):
        with patch.dict(os.environ, {"MEDIA_STORAGE_BACKEND": "local"}):
            response = self.client.post("/sessions/session/videos/multipart/init", headers={"Origin": "https://testserver"}, json={
                "filename": "swing.mp4", "size": 4, "content_type": "video/mp4",
            })
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), {"enabled": False})

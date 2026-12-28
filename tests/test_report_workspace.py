import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pypdf import PdfWriter
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import sessionmaker

from app.database import Base, get_db
from app.models import CoachingSession, SessionVideo, Student, SwingAnalysis
from app.report_workspace_models import ReportAsset, ReportWorkspace
from app.routers import report_workspace as routes
from app.services.media_storage import MediaStore
from app.services.report_workspace_readiness import POSITIONS


@pytest.fixture
def setup_workspace(tmp_path):
    engine = create_engine("sqlite:///" + str(tmp_path / "test.db"), connect_args={"check_same_thread": False})
    @event.listens_for(engine, "connect")
    def foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine, expire_on_commit=False)
    with sessions() as db:
        db.add(Student(id="s", first_name="Test"))
        db.flush()
        db.add(CoachingSession(id="l", student_id="s"))
        db.flush()
        db.add(SessionVideo(id="v", student_id="s", session_id="l", stored_filename="swing.mp4"))
        db.flush()
        db.add(SwingAnalysis(id="a", student_id="s", session_id="l", original_video_id="v",
                             club="8 Iron", camera_view="Face-on"))
        db.commit()
    media = MediaStore("report_workspace", tmp_path / "reports")
    videos = MediaStore("session_videos", tmp_path / "videos")
    videos.save_bytes("swing.mp4", b"test video")
    app = FastAPI()
    @app.middleware("http")
    async def test_owner(request: Request, call_next):
        request.state.golf_owner = "coach" if request.headers.get("x-test-owner") else None
        return await call_next(request)
    app.include_router(routes.router)
    def db_override():
        with sessions() as db:
            yield db
    app.dependency_overrides[get_db] = db_override
    with patch.object(routes, "STORE", media), patch.object(routes, "VIDEO_STORAGE", videos), \
         patch.object(routes, "r2_enabled", return_value=False):
        with TestClient(app) as client:
            yield client, sessions
    engine.dispose()


def test_private_upload_and_review(setup_workspace):
    client, sessions = setup_workspace
    url = "/swing-analysis/a/report-workspace"
    headers = {"x-test-owner": "yes"}
    data = dict(kind="frame", position="P1", source="Original swing", method="Manual")
    files = {"file": ("frame.png", b"\x89PNG\r\n\x1a\nexample", "image/png")}
    assert client.post(url + "/assets", data=data, files=files).status_code == 403
    assert client.post(url + "/assets", data=data, files=files, headers=headers, follow_redirects=False).status_code == 303
    # Redirect target belongs to the full application, so disable following for duplicate requests.
    assert client.post(url + "/assets", data=data, files=files, headers=headers,
                       follow_redirects=False).status_code == 409
    with sessions() as db:
        asset = db.scalar(select(ReportAsset))
        asset_id = asset.id
    assert client.get(url + "/assets/" + asset_id).status_code == 403
    assert client.get(url + "/assets/" + asset_id, headers=headers).status_code == 200
    assert client.post(url + "/assets/" + asset_id + "/approve", headers=headers,
                       follow_redirects=False).status_code == 303
    with sessions() as db:
        analysis, _, _ = routes.scope(db, "a")
        ws = routes.workspace_for(db, analysis)
        state, _, _ = routes.readiness(db, analysis, ws, routes.assets_for(db, ws))
        assert state["state"] == "Awaiting Assets"
        assert next(r for r in state["rows"] if r["label"] == "P1")["state"] == "Available"


def test_complete_report_and_invalidate_on_edit(setup_workspace):
    client, sessions = setup_workspace
    headers = {"x-test-owner": "yes"}
    url = "/swing-analysis/a/report-workspace"
    form = {"unavailable_reviewed": "on", "analysis_reviewed": "on", "drills_reviewed": "on",
            "observations": "Coach observation", "comparison": "Comparison with limitations"}
    for key in (*POSITIONS, "composite", "student_ks", "els_ks"):
        form["unavailable_" + key] = "Source unavailable, reviewed"
    for i in range(1, 6):
        for field in ("name", "setup", "action", "success", "dosage"):
            form[f"drill_{i}_{field}"] = "Coach input"
    assert client.post(url + "/details", data=form, headers=headers, follow_redirects=False).status_code == 303
    writer = PdfWriter()
    for _ in range(3):
        writer.add_blank_page(width=612, height=792)
    pdf = io.BytesIO()
    writer.write(pdf)
    data = dict(kind="report_pdf", source="Report generator", method="Approved template")
    files = {"file": ("report.pdf", pdf.getvalue(), "application/pdf")}
    assert client.post(url + "/assets", data=data, files=files, headers=headers,
                       follow_redirects=False).status_code == 303
    with sessions() as db:
        analysis, _, _ = routes.scope(db, "a")
        ws = routes.workspace_for(db, analysis)
        state, _, _ = routes.readiness(db, analysis, ws, routes.assets_for(db, ws))
        assert state["state"] == "Report Generated"
        report_id = state["latest_report"].id
    assert client.post(url + f"/assets/{report_id}/approve", headers=headers,
                       follow_redirects=False).status_code == 303
    form["observations"] = "Updated"
    client.post(url + "/details", data=form, headers=headers, follow_redirects=False)
    with sessions() as db:
        analysis, _, _ = routes.scope(db, "a")
        ws = routes.workspace_for(db, analysis)
        state, _, _ = routes.readiness(db, analysis, ws, routes.assets_for(db, ws))
        assert state["state"] == "Ready for Report"
        assert ws.approved_at is None
    assert client.post(url + f"/assets/{report_id}/approve", headers=headers,
                       follow_redirects=False).status_code == 409


def test_structured_ks_validation(setup_workspace):
    client, _ = setup_workspace
    response = client.post("/swing-analysis/a/report-workspace/assets",
        data=dict(kind="student_ks", source="Onform", method="Manual", units="deg/s"),
        files={"file": ("ks.json", json.dumps({"measurements": {"pelvis": "invented"}}), "application/json")},
        headers={"x-test-owner": "yes"}, follow_redirects=False)
    assert response.status_code == 422


def test_private_versioned_data_contract(setup_workspace):
    client, _ = setup_workspace
    path = "/swing-analysis/a/report-workspace/data"
    assert client.get(path).status_code == 403
    response = client.get(path, headers={"x-test-owner": "yes"})
    assert response.status_code == 200
    assert response.json()["schema_version"] == "wsbcoie.report-input.v1"
    assert response.json()["source_video_id"] == "v"
    assert "storage_name" not in response.text

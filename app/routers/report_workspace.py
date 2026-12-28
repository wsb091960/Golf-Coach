"""Private coach report workspace. Existing media and lesson routes remain in use."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import CoachingSession, SessionVideo, Student, SwingAnalysis
from app.video_store import VIDEO_STORAGE
from app.report_workspace_models import ReportAsset, ReportWorkspace, utc_now
from app.services.media_storage import MediaStore, r2_enabled
from app.services.report_workspace_readiness import KINDS, POSITIONS, assess, details_of

router = APIRouter(prefix="/swing-analysis", tags=["Report workspace"])
STORE = MediaStore("report_workspace", Path(__file__).resolve().parents[1] / "media" / "report_workspace")
MAX_BYTES = 15 * 1024 * 1024
IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


def owner(request):
    actor = getattr(request.state, "golf_owner", None)
    if not actor:
        raise HTTPException(403, "Coach authorization required")
    return actor


def scope(db, analysis_id, lock=False):
    query = select(SwingAnalysis).where(SwingAnalysis.id == analysis_id)
    if lock:
        query = query.with_for_update()
    analysis = db.scalar(query)
    if not analysis:
        raise HTTPException(404, "Analysis unavailable")
    session = db.get(CoachingSession, analysis.session_id)
    video = db.get(SessionVideo, analysis.original_video_id) if analysis.original_video_id else None
    if (not session or not db.get(Student, analysis.student_id) or session.student_id != analysis.student_id or not video
            or video.session_id != session.id or video.student_id != analysis.student_id):
        raise HTTPException(409, "Student, lesson and source video do not match")
    return analysis, session, video


def begin_write(db):
    if db.get_bind().dialect.name == "sqlite":
        db.connection().exec_driver_sql("BEGIN IMMEDIATE")


def workspace_for(db, analysis, create=False):
    ws = db.scalar(select(ReportWorkspace).where(ReportWorkspace.analysis_id == analysis.id))
    if ws and (ws.student_id != analysis.student_id or ws.session_id != analysis.session_id
               or ws.video_id != analysis.original_video_id):
        raise HTTPException(409, "Report workspace source mismatch")
    if not ws and create:
        ws = ReportWorkspace(analysis_id=analysis.id, student_id=analysis.student_id,
                             session_id=analysis.session_id, video_id=analysis.original_video_id)
        db.add(ws)
        db.flush()
    return ws


def assets_for(db, ws):
    return list(db.scalars(select(ReportAsset).where(ReportAsset.workspace_id == ws.id)
                           .order_by(ReportAsset.uploaded_at)).all()) if ws else []


def touch(ws):
    ws.revision += 1
    ws.approved_asset_id = ws.approved_at = ws.approved_by = None


def asset_store(asset):
    if asset.storage_backend == "legacy_onform":
        return MediaStore("onform_screenshots", Path(__file__).resolve().parents[1] / "media" / "onform_screenshots")
    return STORE


def media_ok(asset):
    try:
        return asset_store(asset).exists(asset.storage_name)
    except Exception:
        return False


def input_fingerprint(analysis, ws, videos):
    values = [analysis.id, analysis.original_video_id, analysis.club, analysis.camera_view,
              analysis.primary_finding, analysis.coaching_observations, analysis.extra_metrics_json,
              ws.revision if ws else 0, sorted((v.id, v.video_type, v.parent_video_id,
              v.stored_filename) for v in videos)]
    return hashlib.sha256(json.dumps(values, default=str, sort_keys=True).encode()).hexdigest()


def readiness(db, analysis, ws, assets):
    # A missing or inaccessible object cannot count as approved evidence.
    checked = []
    for asset in assets:
        values = {c.name: getattr(asset, c.name) for c in ReportAsset.__table__.columns}
        if not media_ok(asset):
            values["processing_status"] = "unavailable"
            values["storage_name"] = ""
            values["input_revision"] = None
        checked.append(SimpleNamespace(**values))
    videos = list(db.scalars(select(SessionVideo).where(
        SessionVideo.session_id == analysis.session_id, SessionVideo.student_id == analysis.student_id)).all())
    def video_available(video):
        try:
            return bool(video.stored_filename and VIDEO_STORAGE.exists(video.stored_filename))
        except Exception:
            return False
    originals = [v for v in videos if v.id == analysis.original_video_id
                 and v.video_type == "original_swing" and video_available(v)]
    onform = [v for v in videos if v.video_type == "onform_analysis" and v.stored_filename
              and v.parent_video_id == analysis.original_video_id and video_available(v)]
    try:
        legacy = json.loads(analysis.extra_metrics_json or "{}").get("lesson_onform_evidence", [])
    except (ValueError, AttributeError, TypeError):
        legacy = []
    screenshots = [r for r in legacy if isinstance(r, dict) and r.get("student_id") == analysis.student_id
                   and r.get("session_id") == analysis.session_id and r.get("video_id") == analysis.original_video_id
                   and r.get("analysis_id") == analysis.id]
    fingerprint = input_fingerprint(analysis, ws, videos)
    result = assess(ws, checked, club=analysis.club or "", view=analysis.camera_view or "",
                    original_count=len(originals), onform_count=len(onform), screenshot_count=len(screenshots), fingerprint=fingerprint)
    return result, videos, screenshots


def redirect(analysis_id):
    return RedirectResponse(f"/swing-analysis/{analysis_id}/coaching#report-readiness", status_code=303)


def valid_content(data, mime):
    return ((mime == "image/png" and data.startswith(b"\x89PNG\r\n\x1a\n"))
            or (mime == "image/jpeg" and data.startswith(b"\xff\xd8\xff"))
            or (mime == "image/webp" and data.startswith(b"RIFF") and data[8:12] == b"WEBP")
            or (mime == "application/pdf" and data.startswith(b"%PDF-"))
            or (mime == "application/json" and isinstance(json.loads(data), (dict, list))))


@router.post("/{analysis_id}/report-workspace/assets")
async def upload(analysis_id: str, request: Request, kind: str = Form(...), position: str = Form(""),
                 source: str = Form(...), method: str = Form(...), extraction_version: str = Form("manual-v1"),
                 units: str = Form(""), confidence: str = Form("unknown"), reference_version: str = Form(""),
                 file: UploadFile = File(...), db: Session = Depends(get_db)):
    owner(request)
    if (kind not in KINDS or (kind == "frame" and position not in POSITIONS)
            or (kind != "frame" and position) or confidence not in {"unknown", "low", "medium", "high"}
            or not source.strip() or not method.strip() or not extraction_version.strip()
            or (kind == "els_ks" and not reference_version.strip())):
        raise HTTPException(422, "Invalid asset metadata")
    mime = file.content_type or ""
    allowed = {"application/pdf"} if kind == "report_pdf" else (
        set(IMAGE_TYPES) | {"application/json"} if kind in {"student_ks", "els_ks"} else set(IMAGE_TYPES))
    if mime not in allowed:
        raise HTTPException(415, "Unsupported file format")
    data = await file.read(MAX_BYTES + 1)
    try:
        valid = 0 < len(data) <= MAX_BYTES and valid_content(data, mime)
    except (ValueError, UnicodeError):
        valid = False
    if not valid:
        raise HTTPException(422, "Invalid or oversized file")
    if mime == "application/json":
        from math import isfinite
        payload = json.loads(data)
        values = payload.get("measurements") if isinstance(payload, dict) else None
        if (not units.strip() or not isinstance(values, dict) or not values or
            not all(v is None or (type(v) in (int, float) and isfinite(v)) for v in values.values())
            or not any(v is not None for v in values.values())):
            raise HTTPException(422, "Structured KS requires finite measurements and units")
    if kind == "report_pdf":
        from io import BytesIO
        from pypdf import PdfReader
        try:
            pdf = PdfReader(BytesIO(data), strict=True)
            if pdf.is_encrypted or len(pdf.pages) != 3:
                raise ValueError("Expected three pages")
        except Exception as exc:
            raise HTTPException(422, "Upload an unencrypted three-page PDF") from exc
    digest = hashlib.sha256(data).hexdigest()
    begin_write(db)
    analysis, _, _ = scope(db, analysis_id, lock=True)
    ws = workspace_for(db, analysis, create=True)
    assets = assets_for(db, ws)
    if any(a.kind == kind and a.sha256 == digest and a.position == position and
           (kind != "report_pdf" or a.input_revision == ws.revision) for a in assets):
        raise HTTPException(409, "This asset is already in the workspace")
    if kind == "report_pdf":
        state, _, _ = readiness(db, analysis, ws, assets)
        if not state["ready_for_report"]:
            raise HTTPException(409, "Complete report readiness before attaching a PDF")
    suffix = IMAGE_TYPES.get(mime, "pdf" if mime == "application/pdf" else "json")
    name = f"{'r2' if r2_enabled() else 'asset'}__{uuid4().hex}.{suffix}"
    asset = ReportAsset(workspace_id=ws.id, kind=kind, position=position,
        original_filename=Path(file.filename or "upload").name[:255], storage_name=name,
        storage_backend="r2" if r2_enabled() else "local", content_type=mime, size_bytes=len(data),
        sha256=digest, source=source.strip()[:255], method=method.strip()[:100],
        extraction_version=extraction_version.strip()[:100], units=units.strip()[:64],
        confidence=confidence, reference_version=reference_version.strip()[:100])
    if kind == "report_pdf":
        asset.report_version = max((a.report_version or 0 for a in assets), default=0) + 1
        asset.input_revision = ws.revision
        _, videos, _ = readiness(db, analysis, ws, assets)
        asset.input_fingerprint = input_fingerprint(analysis, ws, videos)
    else:
        touch(ws)
    STORE.save_bytes(name, data, mime)
    try:
        db.add(asset)
        db.commit()
    except Exception:
        db.rollback()
        try:
            STORE.delete(name)
        except Exception:
            pass
        raise
    return redirect(analysis_id)


@router.post("/{analysis_id}/report-workspace/assets/{asset_id}/approve")
def approve_asset(analysis_id: str, asset_id: str, request: Request, db: Session = Depends(get_db)):
    actor = owner(request)
    begin_write(db)
    analysis, _, _ = scope(db, analysis_id, lock=True)
    ws = workspace_for(db, analysis)
    assets = assets_for(db, ws)
    asset = next((a for a in assets if a.id == asset_id), None)
    if not asset or not media_ok(asset):
        raise HTTPException(404, "Asset unavailable")
    if asset.kind == "report_pdf":
        state, _, _ = readiness(db, analysis, ws, assets)
        if (not state["ready_for_report"] or not state["latest_report"]
                or state["latest_report"].id != asset.id):
            raise HTTPException(409, "Report inputs have changed")
        ws.approved_asset_id, ws.approved_at, ws.approved_by = asset.id, utc_now(), actor
        asset.processing_status, asset.approved_at, asset.approved_by = "approved", ws.approved_at, actor
    elif asset.processing_status != "approved":
        asset.processing_status, asset.approved_at, asset.approved_by = "approved", utc_now(), actor
        touch(ws)
    db.commit()
    return redirect(analysis_id)


@router.post("/{analysis_id}/report-workspace/details")
async def save_details(analysis_id: str, request: Request, db: Session = Depends(get_db)):
    owner(request)
    form = await request.form()
    unavailable = {}
    for key in (*POSITIONS, "composite", "student_ks", "els_ks"):
        reason = str(form.get("unavailable_" + key, "")).strip()[:500]
        if reason:
            unavailable[key] = reason
    drills = []
    for i in range(1, 6):
        drills.append({k: str(form.get(f"drill_{i}_{k}", "")).strip()[:1000]
                       for k in ("name", "setup", "action", "success", "dosage")})
    details = dict(unavailable=unavailable if form.get("unavailable_reviewed") == "on" else {}, analysis=dict(
        observations=str(form.get("observations", ""))[:8000],
        comparison=str(form.get("comparison", ""))[:8000], reviewed=form.get("analysis_reviewed") == "on"),
        drills=drills if any(any(d.values()) for d in drills) else [],
        drills_reviewed=form.get("drills_reviewed") == "on")
    begin_write(db)
    analysis, _, _ = scope(db, analysis_id, lock=True)
    ws = workspace_for(db, analysis, create=True)
    if details_of(ws) != details:
        ws.details_json = json.dumps(details)
        touch(ws)
    db.commit()
    return redirect(analysis_id)


@router.get("/{analysis_id}/report-workspace/assets/{asset_id}")
def read_asset(analysis_id: str, asset_id: str, request: Request, db: Session = Depends(get_db)):
    owner(request)
    analysis, _, _ = scope(db, analysis_id)
    ws = workspace_for(db, analysis)
    asset = next((a for a in assets_for(db, ws) if a.id == asset_id), None)
    if not asset:
        raise HTTPException(404, "Asset unavailable")
    return asset_store(asset).response(request, asset.storage_name, asset.content_type, asset.original_filename)


def panel(db, analysis_id):
    analysis, session, _ = scope(db, analysis_id)
    ws = workspace_for(db, analysis)
    assets = assets_for(db, ws)
    state, videos, screenshots = readiness(db, analysis, ws, assets)
    return dict(workspace=ws, assets=assets, readiness=state, report_videos=videos,
                report_screenshots=screenshots, report_details=details_of(ws) if ws else {},
                lesson_date=session.session_date)


@router.post("/{analysis_id}/report-workspace/import-onform")
def import_onform(analysis_id: str, request: Request, sha256: str = Form(...), kind: str = Form(...),
                  position: str = Form(""), db: Session = Depends(get_db)):
    owner(request)
    if kind not in {"frame", "composite", "student_ks"} or (
        kind == "frame" and position not in POSITIONS
    ) or (kind != "frame" and position):
        raise HTTPException(422, "Invalid evidence classification")
    begin_write(db)
    analysis, _, _ = scope(db, analysis_id, lock=True)
    ws = workspace_for(db, analysis, create=True)
    _, _, screenshots = readiness(db, analysis, ws, assets_for(db, ws))
    item = next((r for r in screenshots if r.get("sha256") == sha256), None)
    if not item or not item.get("stored_filename"):
        raise HTTPException(404, "Scoped Onform screenshot unavailable")
    if any(a.kind == kind and a.sha256 == sha256 and a.position == position for a in assets_for(db, ws)):
        raise HTTPException(409, "Evidence already linked")
    asset = ReportAsset(workspace_id=ws.id, kind=kind, position=position,
        original_filename=item.get("original_filename", "Onform screenshot"),
        storage_name=item["stored_filename"], storage_backend="legacy_onform",
        content_type=item.get("content_type", "image/png"), size_bytes=item.get("size_bytes", 0),
        sha256=sha256, source="Existing Onform screenshot", method="Coach classification",
        extraction_version="legacy-import-v1", confidence="unknown")
    if not media_ok(asset):
        raise HTTPException(404, "Original screenshot file unavailable")
    db.add(asset)
    touch(ws)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "Evidence already linked") from exc
    return redirect(analysis_id)


@router.get("/{analysis_id}/report-workspace/data")
def report_data(analysis_id: str, request: Request, db: Session = Depends(get_db)):
    """Owner-only, versioned input contract for a future WSBCOIE adapter."""
    owner(request)
    analysis, session, _ = scope(db, analysis_id)
    ws = workspace_for(db, analysis)
    assets = assets_for(db, ws)
    state, videos, screenshots = readiness(db, analysis, ws, assets)
    records = []
    for asset in assets:
        available = media_ok(asset)
        record = dict(id=asset.id, kind=asset.kind, position=asset.position,
            source=asset.source, method=asset.method, extraction_version=asset.extraction_version,
            units=asset.units, confidence=asset.confidence, sha256=asset.sha256,
            reference_version=asset.reference_version, status=asset.processing_status if available else "unavailable",
            approved_at=asset.approved_at, report_version=asset.report_version)
        if (available and asset.processing_status == "approved" and asset.content_type == "application/json"
                and asset.kind in {"student_ks", "els_ks"}):
            try:
                record["structured_data"] = json.loads(asset_store(asset).read_bytes(asset.storage_name))
            except (ValueError, OSError, HTTPException):
                record["status"] = "unavailable"
        records.append(record)
    return dict(schema_version="wsbcoie.report-input.v1", analysis_id=analysis.id,
        student_id=analysis.student_id, lesson_id=session.id, lesson_date=session.session_date,
        source_video_id=analysis.original_video_id, club=analysis.club, swing_view=analysis.camera_view,
        revision=ws.revision if ws else 0, input_fingerprint=input_fingerprint(analysis, ws, videos),
        readiness=state["state"], missing=state["missing"], details=details_of(ws) if ws else {},
        videos=[dict(id=v.id, type=v.video_type, view=v.camera_view, parent_id=v.parent_video_id)
                for v in videos],
        existing_screenshots=[dict(sha256=s.get("sha256"), kind=s.get("kind"),
                                  position=s.get("position")) for s in screenshots],
        assets=records, approved_at=ws.approved_at if ws else None)

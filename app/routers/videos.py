from __future__ import annotations

from pathlib import Path
import json
import math
import re
from datetime import datetime
from uuid import UUID, uuid4
from urllib.parse import urlsplit

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Request,
    UploadFile,
)
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import R2MultipartUpload, SessionVideo, SwingAnalysis
from app.store import get_session
from app.video_store import (
    ALLOWED_EXTENSIONS,
    MAX_VIDEO_BYTES,
    VIDEO_ROOT,
    VIDEO_STORAGE,
    create_session_video,
    delete_session_video,
    get_session_video,
)
from app.services.r2_multipart import (
    DEFAULT_URL_TTL_SECONDS,
    MAX_PARTS,
    MIN_PART_SIZE,
    MultipartUploadError,
    R2MultipartUploads,
)


router = APIRouter(
    prefix="/sessions",
    tags=["Session Videos"],
)


# ============================================================
# HELPERS
# ============================================================

CHUNK_BYTES = 512 * 1024
R2_PART_BYTES = 16 * 1024 * 1024
CHUNK_ROOT = VIDEO_ROOT / ".chunk_uploads"


def _multipart_service() -> R2MultipartUploads:
    try:
        return R2MultipartUploads.from_media_store(VIDEO_STORAGE)
    except RuntimeError as exc:
        raise HTTPException(503, "R2 multipart uploads are not configured") from exc


def _multipart_record(session_id: str, upload_id: str, db: Session) -> R2MultipartUpload:
    row = db.get(R2MultipartUpload, str(upload_id))
    if row is None or row.session_id != str(session_id):
        raise HTTPException(404, "Upload not found or expired")
    if (row.created_at and (datetime.utcnow() - row.created_at).total_seconds() > 7 * 86400):
        try:
            _multipart_service().abort(row.object_key, row.r2_upload_id)
        except Exception:
            pass  # R2's seven-day lifecycle rule is the final cleanup guard.
        db.delete(row)
        db.commit()
        raise HTTPException(410, "Upload expired; start a new upload")
    return row


def _multipart_json(row: R2MultipartUpload) -> dict:
    try:
        return json.loads(row.metadata_json or "{}")
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(409, "Upload metadata is invalid")


def _multipart_parts(row: R2MultipartUpload) -> dict[str, dict]:
    try:
        parts = json.loads(row.parts_json or "{}")
        return parts if isinstance(parts, dict) else {}
    except (TypeError, json.JSONDecodeError):
        raise HTTPException(409, "Upload resume data is invalid")


@router.post("/{session_id}/videos/multipart/init", name="session_video_multipart_init")
async def init_r2_multipart_video(session_id: str, request: Request, db: Session = Depends(get_db)):
    coaching_session = _require_session(session_id, db)
    if not VIDEO_STORAGE_ENABLED():
        return {"enabled": False}

    try:
        payload = await request.json()
    except Exception as exc:
        raise HTTPException(400, "Invalid upload request") from exc
    original, ext = _clean_upload_name(str(payload.get("filename") or "swing-video.mp4"))
    try:
        expected_size = int(payload.get("size", 0))
    except (TypeError, ValueError):
        raise HTTPException(400, "Invalid video size")
    if expected_size < 1:
        raise HTTPException(400, "Video file is empty")
    if expected_size > MAX_VIDEO_BYTES:
        raise HTTPException(413, "Video exceeds 750 MB")

    content_type = str(payload.get("content_type") or "video/mp4").strip().lower()
    if len(content_type) > 100 or not (content_type.startswith("video/") or content_type == "application/octet-stream"):
        raise HTTPException(415, "Unsupported video content type")
    video_type = str(payload.get("video_type") or "original_swing").strip()
    if video_type not in {"original_swing", "onform_analysis"}:
        raise HTTPException(400, "Invalid video type")
    parent = None
    parent_video_id = str(payload.get("parent_video_id") or "").strip() or None
    if video_type == "onform_analysis":
        if not parent_video_id:
            raise HTTPException(400, "Original swing is required for Onform analysis")
        parent = _require_original_video(db, session_id, parent_video_id)
    swing_analysis_id = str(payload.get("swing_analysis_id") or "").strip() or None
    if swing_analysis_id:
        swing_analysis = db.get(SwingAnalysis, swing_analysis_id)
        if swing_analysis is None or swing_analysis.session_id != str(session_id):
            raise HTTPException(400, "Swing analysis does not belong to this session")
        if video_type != "original_swing":
            raise HTTPException(400, "Only an original swing MP4 can be attached to this analysis")

    metadata = {
        "title": str(payload.get("title") or Path(original).stem or "Swing Video").strip()[:255],
        "camera_view": str(payload.get("camera_view") or (parent.camera_view if parent else "")).strip()[:50],
        "club": str(payload.get("club") or (parent.club if parent else "")).strip()[:100],
        "shot_number": _parse_shot_number(str(payload.get("shot_number") or (parent.shot_number if parent else ""))),
        "notes": str(payload.get("notes") or "").strip()[:5000],
        "video_type": video_type,
        "parent_video_id": str(parent.id) if parent is not None else None,
        "swing_analysis_id": swing_analysis_id,
    }
    resume_id = str(payload.get("upload_session_id") or "").strip()
    if resume_id:
        row = _multipart_record(session_id, resume_id, db)
        if row.expected_size != expected_size or row.original_filename != original:
            raise HTTPException(409, "Selected file does not match the resumable upload")
        if _multipart_json(row).get("video_type") != video_type:
            raise HTTPException(409, "Upload type does not match the resumable upload")
        remote_parts = _multipart_service().list_parts(row.object_key, row.r2_upload_id)
        hashes = _multipart_parts(row)
        return {"enabled": True, "upload_session_id": row.id, "part_bytes": R2_PART_BYTES,
                "parts": [{**part, "sha256": hashes.get(str(part["part_number"]), {}).get("sha256", "")}
                          for part in remote_parts]}

    stored = f"{session_id}_{uuid4().hex}{ext}"
    object_key = VIDEO_STORAGE.key(stored)
    multipart = _multipart_service()
    try:
        r2_upload_id = multipart.initiate(object_key, content_type=content_type, expected_size=expected_size)
    except (MultipartUploadError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc
    row = R2MultipartUpload(
        id=uuid4().hex, session_id=str(session_id), object_key=object_key,
        r2_upload_id=r2_upload_id, expected_size=expected_size,
        original_filename=original, content_type=content_type,
        metadata_json=json.dumps(metadata, separators=(",", ":")), parts_json="{}",
    )
    db.add(row)
    try:
        db.commit()
    except Exception:
        db.rollback()
        try:
            multipart.abort(object_key, r2_upload_id)
        except Exception:
            pass
        raise HTTPException(503, "Could not save upload resume state")
    return {"enabled": True, "upload_session_id": row.id, "part_bytes": R2_PART_BYTES, "parts": []}


@router.post("/{session_id}/videos/multipart/{upload_id}/part/{part_number}/url",
             name="session_video_multipart_part_url")
async def r2_multipart_part_url(session_id: str, upload_id: str, part_number: int,
                                request: Request, db: Session = Depends(get_db)):
    _require_session(session_id, db)
    row = _multipart_record(session_id, upload_id, db)
    count = math.ceil(row.expected_size / R2_PART_BYTES)
    if part_number < 1 or part_number > count or count > MAX_PARTS:
        raise HTTPException(400, "Invalid multipart part number")
    try:
        payload = await request.json()
        part_size = int(payload.get("size", 0))
    except Exception as exc:
        raise HTTPException(400, "Invalid part request") from exc
    expected_part_size = min(R2_PART_BYTES, row.expected_size - (part_number - 1) * R2_PART_BYTES)
    if part_size != expected_part_size or (part_number < count and part_size < MIN_PART_SIZE):
        raise HTTPException(400, "Invalid multipart part size")
    try:
        url = _multipart_service().presign_part(row.object_key, row.r2_upload_id,
                                                part_number, expires_in=DEFAULT_URL_TTL_SECONDS)
    except MultipartUploadError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"url": url, "expires_in": DEFAULT_URL_TTL_SECONDS}


@router.post("/{session_id}/videos/multipart/{upload_id}/part/{part_number}/record",
             name="session_video_multipart_record_part")
async def record_r2_multipart_part(session_id: str, upload_id: str, part_number: int,
                                  request: Request, db: Session = Depends(get_db)):
    _require_session(session_id, db)
    row = _multipart_record(session_id, upload_id, db)
    try:
        payload = await request.json()
        etag = str(payload.get("etag") or "").strip()
        part_size = int(payload.get("size", 0))
        part_sha256 = str(payload.get("sha256") or "").strip().lower()
    except Exception as exc:
        raise HTTPException(400, "Invalid part receipt") from exc
    if not re.fullmatch(r"[a-f0-9]{64}", part_sha256):
        raise HTTPException(400, "Invalid part SHA-256")
    count = math.ceil(row.expected_size / R2_PART_BYTES)
    expected_size = min(R2_PART_BYTES, row.expected_size - (part_number - 1) * R2_PART_BYTES)
    if part_number < 1 or part_number > count or part_size != expected_size:
        raise HTTPException(400, "Invalid multipart part")
    remote = {part["part_number"]: part for part in _multipart_service().list_parts(row.object_key, row.r2_upload_id)}
    if part_number not in remote or remote[part_number]["etag"] != etag or remote[part_number]["size"] != part_size:
        raise HTTPException(409, "R2 part receipt does not match the uploaded part")
    parts = _multipart_parts(row)
    parts[str(part_number)] = {"etag": etag, "size": part_size, "sha256": part_sha256}
    row.parts_json = json.dumps(parts, separators=(",", ":"))
    db.commit()
    return {"recorded": part_number}


@router.post("/{session_id}/videos/multipart/{upload_id}/complete",
             name="session_video_multipart_complete")
async def complete_r2_multipart_video(session_id: str, upload_id: str,
                                      request: Request, db: Session = Depends(get_db)):
    coaching_session = _require_session(session_id, db)
    row = _multipart_record(session_id, upload_id, db)
    try:
        payload = await request.json()
        submitted_parts = payload.get("parts", [])
        if not isinstance(submitted_parts, list):
            raise ValueError("Invalid multipart part list")
        known_parts = _multipart_parts(row)
        expected_count = math.ceil(row.expected_size / R2_PART_BYTES)
        if len(known_parts) != expected_count or set(known_parts) != {str(n) for n in range(1, expected_count + 1)}:
            raise HTTPException(400, "Video upload is incomplete")
        expected_hashes = {int(number): value["sha256"] for number, value in known_parts.items()}
        verification = _multipart_service().complete(
            row.object_key, row.r2_upload_id, expected_size=row.expected_size,
            expected_part_hashes=expected_hashes, submitted_parts=submitted_parts,
        )
    except HTTPException:
        raise
    except (MultipartUploadError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(400, str(exc)) from exc

    metadata = _multipart_json(row)
    stored = Path(row.object_key).name
    try:
        saved_video = create_session_video(
            db, session_id=str(session_id), student_id=_student_id_from_session(coaching_session),
            title=metadata["title"], camera_view=metadata["camera_view"], club=metadata["club"],
            shot_number=metadata["shot_number"], notes=metadata["notes"],
            original_filename=row.original_filename, stored_filename=stored,
            content_type=row.content_type,
            source="Onform" if metadata["video_type"] == "onform_analysis" else "Golf Coach",
            onform_url="", video_type=metadata["video_type"],
            parent_video_id=metadata["parent_video_id"],
            onform_processed=metadata["video_type"] == "onform_analysis",
            analysis_status="analyzed" if metadata["video_type"] == "onform_analysis" else "not_analyzed",
        )
        swing_analysis_id = metadata.get("swing_analysis_id")
        swing_analysis = db.get(SwingAnalysis, swing_analysis_id) if swing_analysis_id else None
        if swing_analysis is not None:
            swing_analysis.original_video_id = saved_video["id"]
            swing_analysis.camera_view = metadata["camera_view"] or swing_analysis.camera_view
            swing_analysis.club = metadata["club"] or swing_analysis.club
            db.commit()
    except Exception as exc:
        try:
            _multipart_service().client.delete_object(Bucket=VIDEO_STORAGE.bucket, Key=row.object_key)
        except Exception:
            pass
        db.rollback()
        raise HTTPException(503, "Video verified but could not be attached to the session") from exc
    db.delete(row)
    db.commit()
    redirect_url = (f"/swing-analysis/{metadata['swing_analysis_id']}/coaching?video_uploaded=1"
                    if metadata.get("swing_analysis_id") else f"/sessions/{session_id}?video_added=1")
    return {"redirect_url": redirect_url,
            "video": saved_video, "size": verification["size"], "sha256": verification["sha256"]}


@router.delete("/{session_id}/videos/multipart/{upload_id}", name="session_video_multipart_abort")
def abort_r2_multipart_video(session_id: str, upload_id: str, db: Session = Depends(get_db)):
    _require_session(session_id, db)
    row = _multipart_record(session_id, upload_id, db)
    try:
        _multipart_service().abort(row.object_key, row.r2_upload_id)
    except Exception as exc:
        raise HTTPException(503, "Could not abort the R2 upload") from exc
    db.delete(row)
    db.commit()
    return {"aborted": True}


def VIDEO_STORAGE_ENABLED() -> bool:
    from app.services.media_storage import r2_enabled
    return r2_enabled()


def _require_session(session_id: str, db: Session):
    coaching_session = get_session(session_id, db=db)

    if coaching_session is None:
        raise HTTPException(404, "Session not found")

    return coaching_session


def _student_id_from_session(coaching_session) -> str:
    if isinstance(coaching_session, dict):
        return str(coaching_session.get("student_id", ""))

    return str(getattr(coaching_session, "student_id", ""))


def _parse_shot_number(value: str | None) -> int | None:
    text = str(value or "").strip()

    if not text:
        return None

    try:
        return int(text)
    except ValueError:
        return None


def _clean_upload_name(
    filename: str | None,
    fallback: str = "swing-video.mp4",
) -> tuple[str, str]:
    original = Path(filename or fallback).name
    ext = Path(original).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            400,
            "Use MP4, MOV, M4V, or WEBM",
        )

    return original, ext


async def _save_upload_file(
    session_id: str,
    video_file: UploadFile,
) -> tuple[str, str]:
    original, ext = _clean_upload_name(
        video_file.filename,
    )

    stored = f"{session_id}_{uuid4().hex}{ext}"
    destination = VIDEO_ROOT / stored
    destination.parent.mkdir(parents=True, exist_ok=True)
    size = 0
    try:
        with destination.open("wb") as output:
            while block := await video_file.read(1024 * 1024):
                size += len(block)
                if size > MAX_VIDEO_BYTES:
                    raise HTTPException(413, "Video exceeds 750 MB")
                output.write(block)
        if not size:
            raise HTTPException(400, "Video file is empty")
        VIDEO_STORAGE.save_file(stored, destination, video_file.content_type)
    except Exception:
        destination.unlink(missing_ok=True)
        raise

    return original, stored


def _remove_saved_file(stored_filename: str) -> None:
    if not stored_filename:
        return

    VIDEO_STORAGE.delete(stored_filename)


def _require_original_video(
    db: Session,
    session_id: str,
    video_id: str,
):
    row = get_session_video(
        db,
        video_id,
    )

    if row is None or row.session_id != str(session_id):
        raise HTTPException(
            404,
            "Original swing not found",
        )

    if row.video_type != "original_swing":
        raise HTTPException(
            400,
            "Onform analysis must be linked to an Original Swing",
        )

    return row


def _chunk_directory(upload_id: str) -> Path:
    try:
        clean = UUID(str(upload_id)).hex
    except (ValueError, AttributeError):
        raise HTTPException(
            400,
            "Invalid upload identifier",
        )

    path = (CHUNK_ROOT / clean).resolve()
    root = CHUNK_ROOT.resolve()

    if root not in path.parents:
        raise HTTPException(
            400,
            "Invalid upload path",
        )

    return path


# ============================================================
# ONFORM LINK-ONLY RECORD
# ============================================================

@router.post(
    "/{session_id}/videos/onform-link",
    name="session_onform_link_create",
)
def create_onform_video_link(
    session_id: str,
    onform_url: str = Form(...),
    title: str = Form("Onform Swing Video"),
    camera_view: str = Form(""),
    club: str = Form(""),
    notes: str = Form(""),
    db: Session = Depends(get_db),
):
    coaching_session = _require_session(session_id, db)
    url = onform_url.strip()
    parsed = urlsplit(url)
    host = (parsed.hostname or "").lower()
    if parsed.scheme != "https" or not (host == "onform.com" or host.endswith(".onform.com")):
        raise HTTPException(422, "Enter a secure Onform share link.")
    title = title.strip() or "Onform Swing Video"
    if len(title) > 255 or len(camera_view) > 50 or len(club) > 100 or len(notes) > 5000:
        raise HTTPException(422, "Check the title, view, club, and note lengths.")
    create_session_video(
        db,
        session_id=str(session_id),
        student_id=_student_id_from_session(coaching_session),
        title=title,
        camera_view=camera_view.strip(),
        club=club.strip(),
        shot_number=None,
        notes=notes.strip(),
        original_filename="",
        stored_filename="",
        content_type="text/uri-list",
        source="Onform",
        onform_url=url,
        video_type="original_swing",
        parent_video_id=None,
        onform_processed=False,
        analysis_status="ready",
    )
    return RedirectResponse(
        f"/sessions/{session_id}?tab=screenshots#onform-video-links",
        status_code=303,
    )


# ============================================================
# ORIGINAL SWING UPLOAD
# ============================================================

@router.post(
    "/{session_id}/videos",
    name="session_video_upload",
)
async def upload_original_swing(
    session_id: str,
    video_file: UploadFile = File(...),
    title: str = Form("Swing Video"),
    camera_view: str = Form(""),
    club: str = Form(""),
    shot_number: str = Form(""),
    notes: str = Form(""),
    onform_url: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Upload a raw/original swing.

    This route ALWAYS creates video_type='original_swing'.
    It never creates an Onform analysis.
    """

    coaching_session = _require_session(
        session_id,
        db,
    )

    original, stored = await _save_upload_file(
        session_id,
        video_file,
    )

    try:
        create_session_video(
            db,
            session_id=str(session_id),
            student_id=_student_id_from_session(
                coaching_session
            ),
            title=title.strip() or "Swing Video",
            camera_view=camera_view.strip(),
            club=club.strip(),
            shot_number=_parse_shot_number(
                shot_number
            ),
            notes=notes.strip(),
            original_filename=original,
            stored_filename=stored,
            content_type=(
                video_file.content_type
                or "video/mp4"
            ),
            source="Golf Coach",
            onform_url=onform_url.strip(),
            video_type="original_swing",
            parent_video_id=None,
            onform_processed=False,
            analysis_status="not_analyzed",
        )

    except Exception:
        _remove_saved_file(stored)
        raise

    return RedirectResponse(
        f"/sessions/{session_id}?video_added=1",
        status_code=303,
    )


# ============================================================
# DEDICATED ONFORM ANALYSIS UPLOAD
# ============================================================

@router.post(
    "/{session_id}/videos/{parent_video_id}/onform-analysis",
    name="session_onform_analysis_upload",
)
async def upload_onform_analysis(
    session_id: str,
    parent_video_id: str,
    video_file: UploadFile = File(...),
    title: str = Form("Onform Analysis"),
    camera_view: str = Form(""),
    club: str = Form(""),
    shot_number: str = Form(""),
    notes: str = Form(""),
    onform_url: str = Form(""),
    db: Session = Depends(get_db),
):
    """
    Import a completed/exported Onform analysis.

    The parent swing ID is part of the URL, so this route
    ALWAYS creates video_type='onform_analysis' and ALWAYS
    links it to a validated Original Swing.
    """

    coaching_session = _require_session(
        session_id,
        db,
    )

    parent = _require_original_video(
        db,
        session_id,
        parent_video_id,
    )

    original, stored = await _save_upload_file(
        session_id,
        video_file,
    )

    try:
        create_session_video(
            db,
            session_id=str(session_id),
            student_id=_student_id_from_session(
                coaching_session
            ),
            title=title.strip() or "Onform Analysis",
            camera_view=(
                camera_view.strip()
                or parent.camera_view
                or ""
            ),
            club=(
                club.strip()
                or parent.club
                or ""
            ),
            shot_number=(
                _parse_shot_number(shot_number)
                if str(shot_number or "").strip()
                else parent.shot_number
            ),
            notes=notes.strip(),
            original_filename=original,
            stored_filename=stored,
            content_type=(
                video_file.content_type
                or "video/mp4"
            ),
            source="Onform",
            onform_url=onform_url.strip(),
            video_type="onform_analysis",
            parent_video_id=str(parent.id),
            onform_processed=True,
            analysis_status="analyzed",
        )

    except Exception:
        _remove_saved_file(stored)
        raise

    return RedirectResponse(
        f"/sessions/{session_id}?onform_analysis_added=1",
        status_code=303,
    )


# ============================================================
# STREAM
# ============================================================

@router.get(
    "/{session_id}/videos/{video_id}/stream",
    name="session_video_stream",
)
def stream_session_video(
    request: Request,
    session_id: str,
    video_id: str,
    db: Session = Depends(get_db),
):
    row = get_session_video(
        db,
        video_id,
    )

    if row is None or row.session_id != str(session_id):
        raise HTTPException(
            404,
            "Video not found",
        )

    return VIDEO_STORAGE.response(request, row.stored_filename,
        row.content_type, row.original_filename)



# ============================================================
# DOWNLOAD
# ============================================================

@router.get(
    "/{session_id}/videos/{video_id}/download",
    name="session_video_download",
)
def download_session_video(
    request: Request,
    session_id: str,
    video_id: str,
    db: Session = Depends(get_db),
):
    row = get_session_video(
        db,
        video_id,
    )

    if row is None or row.session_id != str(session_id):
        raise HTTPException(
            404,
            "Video not found",
        )

    return VIDEO_STORAGE.response(request, row.stored_filename,
        row.content_type, row.original_filename, download=True)



# ============================================================
# DELETE
# ============================================================

@router.post(
    "/{session_id}/videos/{video_id}/delete",
    name="session_video_delete",
)
def remove_session_video(
    session_id: str,
    video_id: str,
    db: Session = Depends(get_db),
):
    row = get_session_video(
        db,
        video_id,
    )

    if row is None or row.session_id != str(session_id):
        raise HTTPException(
            404,
            "Video not found",
        )

    import os
    if os.getenv("GOLF_INTAKE_DEV") == "1" and row.source == "Student upload":
        from app.intake.portal import Clip
        if db.query(Clip).filter(Clip.video == video_id).first():
            raise HTTPException(409, "Video belongs to an intake lesson")
    has_linked_analysis_video = db.query(SessionVideo.id).filter(
        SessionVideo.parent_video_id == str(video_id)
    ).first() is not None
    has_linked_swing_analysis = db.query(SwingAnalysis.id).filter(
        SwingAnalysis.original_video_id == str(video_id)
    ).first() is not None
    if has_linked_analysis_video or has_linked_swing_analysis:
        raise HTTPException(
            409,
            "Delete linked analysis videos and swing analyses before deleting this original video",
        )

    try:
        delete_session_video(db, video_id)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(503, "Video deletion could not be completed safely") from exc

    return RedirectResponse(
        f"/sessions/{session_id}",
        status_code=303,
    )


# ============================================================
# CHUNKED UPLOAD SUPPORT
# ============================================================

@router.post(
    "/{session_id}/videos/chunked/init",
    name="session_video_chunk_init",
)
def init_chunked_video(
    session_id: str,
    db: Session = Depends(get_db),
):
    _require_session(
        session_id,
        db,
    )

    CHUNK_ROOT.mkdir(
        parents=True,
        exist_ok=True,
    )

    upload_id = uuid4().hex
    directory = CHUNK_ROOT / upload_id

    directory.mkdir(
        parents=True,
        exist_ok=False,
    )

    return {
        "upload_id": upload_id,
        "chunk_bytes": CHUNK_BYTES,
    }


@router.post(
    "/{session_id}/videos/chunked/{upload_id}/part/{index}",
    name="session_video_chunk",
)
async def upload_video_chunk(
    session_id: str,
    upload_id: str,
    index: int,
    request: Request,
    db: Session = Depends(get_db),
):
    _require_session(
        session_id,
        db,
    )

    if index < 0 or index > 10000:
        raise HTTPException(
            400,
            "Invalid chunk index",
        )

    directory = _chunk_directory(
        upload_id
    )

    if not directory.exists():
        raise HTTPException(
            404,
            "Upload not found or expired",
        )

    content = await request.body()

    if not content or len(content) > CHUNK_BYTES:
        raise HTTPException(
            400,
            "Invalid video chunk",
        )

    (
        directory
        / f"{index:06d}.part"
    ).write_bytes(content)

    return {
        "received": index,
    }


@router.post(
    "/{session_id}/videos/chunked/{upload_id}/finalize",
    name="session_video_chunk_finalize",
)
async def finalize_chunked_video(
    session_id: str,
    upload_id: str,
    request: Request,
    db: Session = Depends(get_db),
):
    """
    Backward-compatible chunked upload endpoint.

    Supports:
      video_type='original_swing'
      video_type='onform_analysis' + parent_video_id
    """

    coaching_session = _require_session(
        session_id,
        db,
    )

    payload = await request.json()

    original, ext = _clean_upload_name(
        str(
            payload.get("filename")
            or "swing-video.mp4"
        )
    )

    try:
        total_chunks = int(
            payload.get(
                "total_chunks",
                0,
            )
        )
    except (TypeError, ValueError):
        raise HTTPException(
            400,
            "Invalid chunk count",
        )

    directory = _chunk_directory(
        upload_id
    )

    parts = [
        directory / f"{i:06d}.part"
        for i in range(total_chunks)
    ]

    if (
        total_chunks < 1
        or any(
            not part.exists()
            for part in parts
        )
    ):
        raise HTTPException(
            400,
            "Video upload is incomplete",
        )

    total_bytes = sum(
        part.stat().st_size
        for part in parts
    )

    if total_bytes > MAX_VIDEO_BYTES:
        raise HTTPException(
            413,
            "Video exceeds 750 MB",
        )

    stored = f"{session_id}_{uuid4().hex}{ext}"
    destination = VIDEO_ROOT / stored

    video_type = str(
        payload.get("video_type")
        or "original_swing"
    ).strip()

    parent_video_id = str(
        payload.get("parent_video_id")
        or ""
    ).strip() or None

    parent = None

    swing_analysis_id = str(
        payload.get("swing_analysis_id") or ""
    ).strip()
    swing_analysis = None
    if swing_analysis_id:
        swing_analysis = db.get(SwingAnalysis, swing_analysis_id)
        if swing_analysis is None or swing_analysis.session_id != str(session_id):
            raise HTTPException(400, "Swing analysis does not belong to this session")
        if video_type != "original_swing":
            raise HTTPException(400, "Only an original swing MP4 can be attached to this analysis")

    if video_type == "onform_analysis":
        if not parent_video_id:
            raise HTTPException(
                400,
                "Original swing is required for Onform analysis",
            )

        parent = _require_original_video(
            db,
            session_id,
            parent_video_id,
        )

    elif video_type != "original_swing":
        raise HTTPException(
            400,
            "Invalid video type",
        )

    try:
        with destination.open("wb") as output:
            for part in parts:
                with part.open("rb") as source:
                    while block := source.read(
                        1024 * 1024
                    ):
                        output.write(block)

        title = str(
            payload.get("title")
            or (
                "Onform Analysis"
                if video_type == "onform_analysis"
                else "Swing Video"
            )
        ).strip()

        camera_view = str(
            payload.get("camera_view")
            or ""
        ).strip()

        club = str(
            payload.get("club")
            or ""
        ).strip()

        shot_number = _parse_shot_number(
            str(
                payload.get("shot_number")
                or ""
            )
        )

        if parent is not None:
            camera_view = (
                camera_view
                or parent.camera_view
                or ""
            )

            club = (
                club
                or parent.club
                or ""
            )

            if shot_number is None:
                shot_number = parent.shot_number

        VIDEO_STORAGE.save_file(stored, destination,
            str(payload.get("content_type") or "video/mp4"))

        saved_video = create_session_video(
            db,
            session_id=str(session_id),
            student_id=_student_id_from_session(
                coaching_session
            ),
            title=title,
            camera_view=camera_view,
            club=club,
            shot_number=shot_number,
            notes=str(
                payload.get("notes")
                or ""
            ).strip(),
            original_filename=original,
            stored_filename=stored,
            content_type=str(
                payload.get("content_type")
                or "video/mp4"
            ),
            source=(
                "Onform"
                if video_type == "onform_analysis"
                else "Golf Coach"
            ),
            onform_url=str(
                payload.get("onform_url")
                or ""
            ).strip(),
            video_type=video_type,
            parent_video_id=(
                str(parent.id)
                if parent is not None
                else None
            ),
            onform_processed=(
                video_type == "onform_analysis"
            ),
            analysis_status=(
                "analyzed"
                if video_type == "onform_analysis"
                else "not_analyzed"
            ),
        )

        if swing_analysis is not None:
            swing_analysis.original_video_id = saved_video["id"]
            swing_analysis.camera_view = camera_view or swing_analysis.camera_view
            swing_analysis.club = club or swing_analysis.club
            db.commit()

    except Exception:
        _remove_saved_file(stored)
        raise

    finally:
        for part in parts:
            if part.exists():
                part.unlink()

        if directory.exists():
            try:
                directory.rmdir()
            except OSError:
                pass

    redirect_url = (
        f"/swing-analysis/{swing_analysis.id}/coaching?video_uploaded=1"
        if swing_analysis is not None
        else f"/sessions/{session_id}?video_added=1"
    )
    return {"redirect_url": redirect_url}

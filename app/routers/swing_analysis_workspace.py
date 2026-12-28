from __future__ import annotations

import os
import io
import hashlib
import re
import zipfile
from typing import Any
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import CoachingSession, SessionScreenshot, SessionVideo, Shot, Student, SwingAnalysis
from app.swing_analysis_store import (
    OBSERVATION_ONLY_SOURCE,
    P_POSITIONS,
    analysis_to_dict,
    get_analysis,
    initialize_p_checkpoints,
    link_garmin_shot,
    update_checkpoint,
)


router = APIRouter(
    prefix="/swing-analysis",
    tags=["Swing Analysis Workspace"],
)

templates = Jinja2Templates(
    directory="app/templates"
)


ANALYSIS_TEXT_FIELDS = {
    "tgm_pattern",
    "tgm_stationary_head",
    "tgm_balance",
    "tgm_rhythm",
    "tgm_club_path",
    "tgm_clubface_alignment",
    "tgm_timing",
    "tgm_power_accumulator_1",
    "tgm_power_accumulator_2",
    "tgm_power_accumulator_3",
    "tgm_power_accumulator_4",
    "tgm_plane_notes",
    "tgm_component_notes",

    "tpi_swing_characteristics",
    "tpi_mobility_observations",
    "tpi_stability_observations",
    "tpi_balance_observations",
    "tpi_sequencing_observations",
    "tpi_screen_reason",

    "garmin_summary",
    "ball_flight_summary",
    "movement_to_impact_summary",

    "primary_finding",
    "secondary_findings",
    "likely_compensations",
    "primary_priority",
    "coaching_observations",
    "recommended_drills",
    "player_feels",
    "coach_notes",
}

ANALYSIS_FLOAT_FIELDS = {
    "max_pelvis_rotation",
    "max_torso_rotation",
    "max_x_factor",
    "max_x_factor_stretch",
    "address_spine_tilt",
    "top_shoulder_tilt",
    "top_hip_tilt",
    "finish_balance_offset",
    "head_c7_stability_score",
    "rhythm_score",
    "sequencing_score",
}

ANALYSIS_BOOL_FIELDS = {
    "tpi_physical_screen_recommended",
}


def _shot_dict(shot: Shot) -> dict[str, Any]:
    return {
        "id": shot.id,
        "shot_number": shot.shot_number,
        "club": shot.club,
        "shot_shape": shot.shot_shape,
        "included": bool(shot.included),
        "ball_speed": shot.ball_speed,
        "club_speed": shot.club_speed,
        "smash_factor": shot.smash_factor,
        "launch_angle": shot.launch_angle,
        "launch_direction": shot.launch_direction,
        "spin_rate": shot.spin_rate,
        "spin_axis": shot.spin_axis,
        "carry_distance": shot.carry_distance,
        "total_distance": shot.total_distance,
        "apex_height": shot.apex_height,
        "attack_angle": shot.attack_angle,
        "club_path": shot.club_path,
        "club_face": shot.club_face,
        "face_to_path": shot.face_to_path,
        "offline_distance": shot.offline_distance,
    }


def _workspace_context(db: Session, analysis_id: str) -> dict[str, Any]:
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")

    shots = list(
        db.scalars(
            select(Shot)
            .where(Shot.session_id == analysis.session_id)
            .order_by(Shot.shot_number.asc(), Shot.created_at.asc())
        ).all()
    )

    latest_onform_import = _latest_onform_import(analysis)

    student = db.scalar(
        select(Student).where(Student.id == analysis.student_id)
    )
    primary_goal = (
        str(student.primary_goal or "").strip()
        if student is not None
        else ""
    )

    available_original_videos = list(
        db.scalars(
            select(SessionVideo)
            .where(
                SessionVideo.session_id == analysis.session_id,
                SessionVideo.student_id == analysis.student_id,
                SessionVideo.video_type == "original_swing",
                SessionVideo.source != OBSERVATION_ONLY_SOURCE,
            )
            .order_by(SessionVideo.created_at.desc())
        ).all()
    )
    guest_videos = []
    if os.getenv("GOLF_INTAKE_DEV") == "1":
        from app.intake.portal import Clip, IntakeLesson, OnformConsent
        guest_videos = db.execute(
            select(SessionVideo, SwingAnalysis.id, Clip.slot, OnformConsent.lesson)
            .join(Clip, Clip.video == SessionVideo.id)
            .join(IntakeLesson, IntakeLesson.id == Clip.lesson)
            .outerjoin(OnformConsent, OnformConsent.lesson == IntakeLesson.id)
            .join(SwingAnalysis, SwingAnalysis.original_video_id == SessionVideo.id)
            .where(IntakeLesson.submitted.is_(True), IntakeLesson.session_id == analysis.session_id,
                   SessionVideo.session_id == analysis.session_id, SessionVideo.student_id == analysis.student_id,
                   SwingAnalysis.session_id == analysis.session_id, SwingAnalysis.student_id == analysis.student_id)
            .order_by(Clip.slot)
        ).all()
    observation_only = bool(
        analysis.original_video
        and analysis.original_video.source == OBSERVATION_ONLY_SOURCE
    )

    return {
        "analysis": analysis_to_dict(analysis),
        "shots": [_shot_dict(shot) for shot in shots],
        "latest_onform_import": latest_onform_import,
        "onform_import_history": _onform_import_history(analysis),
        "primary_goal": primary_goal,
        "is_observation_only": observation_only,
        "available_original_videos": available_original_videos,
        "guest_videos": guest_videos,
        "lesson_evidence": json.loads(analysis.extra_metrics_json or "{}").get("lesson_onform_evidence", []) if guest_videos else [],
    }


@router.get(
    "",
    response_class=HTMLResponse,
    name="swing_analysis_list",
)
def swing_analysis_list(
    request: Request,
    db: Session = Depends(get_db),
):
    analyses = list(
        db.scalars(
            select(SwingAnalysis)
            .options(
                selectinload(SwingAnalysis.session).selectinload(CoachingSession.student),
                selectinload(SwingAnalysis.original_video),
            )
            .order_by(SwingAnalysis.updated_at.desc())
        ).all()
    )
    return templates.TemplateResponse(
        request=request,
        name="swing_analysis_list.html",
        context={
            "page_title": "Coaching Analysis",
            "analyses": analyses,
        },
    )


@router.get(
    "/new",
    response_class=HTMLResponse,
    name="swing_analysis_new",
)
def swing_analysis_new(request: Request, session_id: str = "", db: Session = Depends(get_db)):
    sessions = list(
        db.scalars(
            select(CoachingSession)
            .options(selectinload(CoachingSession.student))
            .order_by(CoachingSession.session_date.desc(), CoachingSession.created_at.desc())
        ).all()
    )
    return templates.TemplateResponse(
        request=request,
        name="swing_analysis_new.html",
        context={
            "page_title": "Start Coaching Analysis",
            "sessions": sessions,
            "selected_session_id": session_id if any(str(item.id) == session_id for item in sessions) else "",
        },
    )


@router.post("/observation", name="swing_analysis_observation_create")
def swing_analysis_observation_create(
    session_id: str = Form(...),
    club: str = Form(""),
    observed_pattern: str = Form(""),
    ball_flight_summary: str = Form(""),
    primary_priority: str = Form(""),
    db: Session = Depends(get_db),
):
    session = db.get(CoachingSession, str(session_id))
    if session is None:
        raise HTTPException(404, "Coaching session not found")

    observation = str(observed_pattern or "").strip()
    if not observation:
        raise HTTPException(422, "Enter at least one observation to start the assessment.")

    selected_club = str(club or "").strip()
    placeholder = SessionVideo(
        id=str(uuid4()),
        session_id=session.id,
        student_id=session.student_id,
        title="Observation-only assessment",
        video_type="reference",
        source=OBSERVATION_ONLY_SOURCE,
        camera_view="Observation only",
        club=selected_club,
        original_filename="",
        stored_filename="",
        content_type="",
        notes="No swing video was provided. This assessment began from coach observations.",
    )
    db.add(placeholder)
    db.flush()

    analysis = SwingAnalysis(
        id=str(uuid4()),
        session_id=session.id,
        student_id=session.student_id,
        original_video_id=placeholder.id,
        status="draft",
        camera_view="Observation only",
        club=selected_club,
        primary_finding=observation,
        coaching_observations=observation,
        ball_flight_summary=str(ball_flight_summary or "").strip(),
        primary_priority=str(primary_priority or "").strip(),
    )
    db.add(analysis)
    db.flush()
    initialize_p_checkpoints(db, analysis)
    db.commit()

    return RedirectResponse(
        url=f"/swing-analysis/{analysis.id}/coaching",
        status_code=303,
    )


@router.post("/{analysis_id}/workspace/original-video", name="swing_analysis_original_video_link")
def swing_analysis_original_video_link(
    analysis_id: str,
    video_id: str = Form(...),
    db: Session = Depends(get_db),
):
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")

    video = db.get(SessionVideo, str(video_id))
    if (
        video is None
        or video.session_id != analysis.session_id
        or video.student_id != analysis.student_id
        or video.video_type != "original_swing"
        or video.source == OBSERVATION_ONLY_SOURCE
    ):
        raise HTTPException(400, "Choose an original swing video from this coaching session.")

    previous_video = analysis.original_video
    analysis.original_video_id = video.id
    analysis.camera_view = video.camera_view or analysis.camera_view
    analysis.club = analysis.club or video.club or ""

    # Keep the hidden observation placeholder: original_video_id has
    # ON DELETE CASCADE, so deleting it would also delete this assessment.

    db.commit()
    return RedirectResponse(
        url=f"/swing-analysis/{analysis.id}/coaching",
        status_code=303,
    )


@router.get(
    "/{analysis_id}/workspace",
    response_class=RedirectResponse,
    name="swing_analysis_workspace",
)
def swing_analysis_workspace(
    request: Request,
    analysis_id: str,
    db: Session = Depends(get_db),
):
    _workspace_context(db, analysis_id)
    return RedirectResponse(
        url=f"/swing-analysis/{analysis_id}/coaching",
        status_code=303,
    )


@router.get(
    "/{analysis_id}/onform-import",
    response_class=HTMLResponse,
    name="swing_analysis_onform_import",
)
def swing_analysis_onform_import(
    request: Request,
    analysis_id: str,
    db: Session = Depends(get_db),
):
    _workspace_context(db, analysis_id)
    return RedirectResponse(
        url=f"/swing-analysis/{analysis_id}/coaching#onform-screenshot-import",
        status_code=303,
    )

@router.get(
    "/{analysis_id}/p-position",
    response_class=HTMLResponse,
    name="swing_analysis_p_position",
)
def swing_analysis_p_position(
    request: Request,
    analysis_id: str,
    db: Session = Depends(get_db),
):
    context = _workspace_context(db, analysis_id)
    return templates.TemplateResponse(
        request=request,
        name="swing_analysis_p_position.html",
        context={
            "page_title": "P-Position Analysis",
            **context,
        },
    )


def _preview_analysis() -> dict[str, Any]:
    """Synthetic, read-only data for the isolated UI preview service."""
    checkpoints = []
    for order, point in enumerate(P_POSITIONS, start=1):
        checkpoints.append({
            "id": f"preview-{point[0]}",
            "analysis_id": "preview",
            "position": point[0],
            "position_order": order,
            "time_seconds": round(0.25 + (order - 1) * 0.12, 2),
            "frame_number": order * 14,
            "measurement_source": "Preview example",
            "confidence": 0.8,
        })
    shot = {
        "id": "preview-shot",
        "shot_number": 1,
        "club": "Driver",
        "shot_shape": "Pull",
        "source": "Preview example",
        "included": True,
        "ball_speed": 121.4,
        "club_speed": 82.0,
        "smash_factor": 1.48,
        "launch_angle": 13.5,
        "launch_direction": 1.2,
        "spin_rate": 2450,
        "spin_axis": -1.5,
        "carry_distance": 194.0,
        "total_distance": 210.0,
        "apex_height": 28.0,
        "attack_angle": -3.0,
        "club_path": -2.4,
        "club_face": 1.2,
        "face_to_path": 3.6,
        "offline_distance": 8.0,
    }
    analysis = {
        "id": "preview",
        "session_id": "preview",
        "student_id": "preview",
        "original_video_id": None,
        "onform_analysis_video_id": None,
        "shot_id": shot["id"],
        "status": "coach_reviewed",
        "camera_view": "Face On",
        "club": "Driver",
        "original_video": {
            "id": None,
            "title": "Driver · Chicken-wing finish example",
            "camera_view": "Face On",
            "club": "Driver",
        },
        "shot": shot,
        "checkpoints": checkpoints,
        "tgm_pattern": "undetermined",
        "tgm_stationary_head": "Review the head/C7 reference through impact.",
        "tgm_balance": "Check whether the finish is stable and repeatable.",
        "tgm_rhythm": "Assess rhythm across comparable swings.",
        "tgm_club_path": "R10 path example: 2.4° left.",
        "tgm_clubface_alignment": "R10 face example: 1.2° open.",
        "tgm_timing": "Confirm sequence and release timing from video.",
        "tgm_power_accumulator_1": "",
        "tgm_power_accumulator_2": "",
        "tgm_power_accumulator_3": "",
        "tgm_power_accumulator_4": "",
        "tgm_plane_notes": "",
        "tgm_component_notes": "",
        "tpi_swing_characteristics": "A finish observation is not a physical diagnosis.",
        "tpi_mobility_observations": "Pending coach screen.",
        "tpi_stability_observations": "Pending coach screen.",
        "tpi_balance_observations": "Pending coach screen.",
        "tpi_sequencing_observations": "Pending coach review.",
        "tpi_physical_screen_recommended": False,
        "tpi_screen_reason": "",
        "max_pelvis_rotation": None,
        "max_torso_rotation": None,
        "max_x_factor": None,
        "max_x_factor_stretch": None,
        "address_spine_tilt": None,
        "top_shoulder_tilt": None,
        "top_hip_tilt": None,
        "finish_balance_offset": None,
        "head_c7_stability_score": None,
        "rhythm_score": None,
        "sequencing_score": None,
        "garmin_summary": "Illustrative R10 readings; not a real student's data.",
        "ball_flight_summary": "Start direction and curvature need confirmation across shots.",
        "movement_to_impact_summary": "Assess the movement through impact; do not infer a cause from the finish alone.",
        "primary_finding": "Example observation: lead elbow flexes and separates through impact.",
        "secondary_findings": "",
        "likely_compensations": "Working hypothesis only; verify with P-position review and ball-flight evidence.",
        "primary_priority": "Investigate connection and release first; confirm the relevant impact conditions.",
        "coaching_observations": "Chicken-wing finish shown as an observation, not a diagnosis.",
        "recommended_drills": "Example drill: half swings with a towel under the arms. Coach selects after assessment.",
        "player_feels": "Finish balanced; keep the arm structure connected through impact.",
        "coach_notes": "Preview data only.",
        "extra_metrics_json": "{}",
    }
    return {"analysis": analysis, "shots": [shot], "latest_onform_import": None,
            "primary_goal": "Start the ball on the target line."}


@router.get(
    "/{analysis_id}/coaching",
    response_class=HTMLResponse,
    name="swing_analysis_coaching",
)
def swing_analysis_coaching(
    request: Request,
    analysis_id: str,
    db: Session = Depends(get_db),
):
    if analysis_id == "preview" and os.getenv("GOLF_PREVIEW_MODE") == "1":
        context = _preview_analysis()
        return templates.TemplateResponse(
            request=request,
            name="swing_analysis_coaching.html",
            context={
                "page_title": "Coaching Analysis Preview",
                "is_preview": True,
                "onform_import_history": [],
                **context,
            },
            headers={"Cache-Control": "no-store"},
        )

    context = _workspace_context(db, analysis_id)
    from app.routers.report_workspace import panel
    try:
        context["report_panel"] = panel(db, analysis_id)
    except HTTPException as exc:
        context["report_panel_error"] = str(exc.detail)
    return templates.TemplateResponse(
        request=request,
        name="swing_analysis_coaching.html",
        context={
            "page_title": "Coaching Analysis",
            "is_preview": False,
            **context,
        },
        headers={"Cache-Control": "no-store"},
    )

@router.patch(
    "/{analysis_id}/workspace",
    name="swing_analysis_workspace_update",
)
def swing_analysis_workspace_update(
    analysis_id: str,
    payload: dict[str, Any],
    db: Session = Depends(get_db),
):
    analysis = get_analysis(
        db,
        analysis_id,
    )

    if analysis is None:
        raise HTTPException(
            404,
            "Swing analysis not found",
        )

    for key in ANALYSIS_TEXT_FIELDS:
        if key in payload:
            value = payload[key]
            setattr(
                analysis,
                key,
                "" if value is None else str(value),
            )

    for key in ANALYSIS_FLOAT_FIELDS:
        if key not in payload:
            continue

        value = payload[key]

        if value in ("", None):
            setattr(
                analysis,
                key,
                None,
            )
            continue

        try:
            setattr(
                analysis,
                key,
                float(value),
            )
        except (TypeError, ValueError):
            raise HTTPException(
                422,
                f"{key} must be numeric",
            )

    for key in ANALYSIS_BOOL_FIELDS:
        if key in payload:
            setattr(
                analysis,
                key,
                bool(payload[key]),
            )

    if "status" in payload:
        status = str(
            payload["status"] or ""
        ).strip()

        allowed_statuses = {
            "draft",
            "measured",
            "analyzed",
            "coach_reviewed",
            "complete",
        }

        if status not in allowed_statuses:
            raise HTTPException(
                422,
                "Invalid analysis status",
            )

        analysis.status = status

    db.commit()

    refreshed = get_analysis(
        db,
        analysis.id,
    )

    return analysis_to_dict(
        refreshed or analysis
    )


@router.post(
    "/{analysis_id}/workspace/shot/{shot_id}",
    name="swing_analysis_workspace_link_shot",
)
def swing_analysis_workspace_link_shot(
    analysis_id: str,
    shot_id: str,
    db: Session = Depends(get_db),
):
    try:
        analysis = link_garmin_shot(
            db,
            analysis_id,
            shot_id,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            str(exc),
        )

    return analysis_to_dict(
        analysis
    )


@router.patch(
    "/{analysis_id}/workspace/checkpoint/{position}",
    name="swing_analysis_workspace_checkpoint_update",
)
def swing_analysis_workspace_checkpoint_update(
    analysis_id: str,
    position: str,
    payload: dict[str, Any],
    db: Session = Depends(get_db),
):
    try:
        checkpoint = update_checkpoint(
            db,
            analysis_id,
            position,
            payload,
        )
    except ValueError as exc:
        raise HTTPException(
            400,
            str(exc),
        )

    return {
        "id": checkpoint.id,
        "analysis_id": checkpoint.analysis_id,
        "position": checkpoint.position,
        "position_order": checkpoint.position_order,
        "frame_number": checkpoint.frame_number,
        "time_seconds": checkpoint.time_seconds,
        "pelvis_rotation": checkpoint.pelvis_rotation,
        "torso_rotation": checkpoint.torso_rotation,
        "x_factor": checkpoint.x_factor,
        "shoulder_tilt": checkpoint.shoulder_tilt,
        "hip_tilt": checkpoint.hip_tilt,
        "spine_tilt": checkpoint.spine_tilt,
        "shaft_angle": checkpoint.shaft_angle,
        "lead_arm_angle": checkpoint.lead_arm_angle,
        "trail_arm_angle": checkpoint.trail_arm_angle,
        "tgm_observation": checkpoint.tgm_observation,
        "tpi_observation": checkpoint.tpi_observation,
        "biomechanical_observation": checkpoint.biomechanical_observation,
        "coaching_observation": checkpoint.coaching_observation,
        "measurement_source": checkpoint.measurement_source,
        "confidence": checkpoint.confidence,
        "extra_metrics_json": checkpoint.extra_metrics_json,
    }

# Phase 5.2.5A — Two-Screenshot Onform Import Fix
import json
from pathlib import Path
from uuid import uuid4
from fastapi import File, Form, UploadFile
from app.services.media_storage import MediaStore
from app.models import SwingCheckpoint

ONFORM_SCREENSHOT_DIR = Path("app/media/onform_screenshots")
ONFORM_SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
ONFORM_STORAGE = MediaStore("onform_screenshots", ONFORM_SCREENSHOT_DIR)

SHOT_SCREENSHOT_FIELDS = {
    "ball_speed", "club_speed", "smash_factor", "launch_angle",
    "launch_direction", "spin_rate", "spin_axis", "carry_distance",
    "total_distance", "apex_height", "attack_angle", "club_path",
    "club_face", "face_to_path", "offline_distance",
}
CHECKPOINT_SCREENSHOT_FIELDS = {
    "pelvis_rotation", "torso_rotation", "x_factor", "shoulder_tilt",
    "hip_tilt", "spine_tilt", "shaft_angle",
}
ANALYSIS_SCREENSHOT_FIELDS = {
    "max_pelvis_rotation", "max_torso_rotation", "max_x_factor",
    "max_x_factor_stretch", "address_spine_tilt", "top_shoulder_tilt",
    "top_hip_tilt",
}
ALLOWED_SCREENSHOT_TYPES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
}
MAX_SCREENSHOT_BYTES = 15 * 1024 * 1024


def _latest_onform_import(analysis: SwingAnalysis) -> dict[str, Any] | None:
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
    except (TypeError, json.JSONDecodeError):
        return None
    if not isinstance(extra, dict):
        return None
    imports = extra.get("onform_screenshot_imports")
    if not isinstance(imports, list) or not imports:
        return None
    latest = imports[-1]
    if not isinstance(latest, dict):
        return None

    result = dict(latest)
    screenshots = []
    for index, item in enumerate(latest.get("screenshots") or [], start=1):
        if not isinstance(item, dict):
            continue
        stored_name = str(item.get("stored_filename") or "")
        if not stored_name:
            continue
        saved = dict(item)
        saved["slot"] = index
        saved["url"] = (
            f"/swing-analysis/{analysis.id}/workspace/"
            f"onform-screenshot/{stored_name}"
        )
        saved["available"] = ONFORM_STORAGE.exists(stored_name)
        screenshots.append(saved)
    screenshots.sort(key=lambda item: int(str(item.get("position") or "P99")[1:]) if str(item.get("position") or "").startswith("P") and str(item.get("position") or "P")[1:].isdigit() else item["slot"])
    result["screenshots"] = screenshots
    result["metrics"] = latest.get("metrics") if isinstance(latest.get("metrics"), dict) else {}
    result["position_metrics"] = latest.get("position_metrics") if isinstance(latest.get("position_metrics"), dict) else {}
    result["kinematic_sequence"] = (
        latest.get("kinematic_sequence")
        if isinstance(latest.get("kinematic_sequence"), dict)
        else {}
    )
    result["sequence_text_by_position"] = result["kinematic_sequence"].get("ocr_text_by_position", {})
    return result


def _onform_import_history(analysis: SwingAnalysis) -> list[dict[str, Any]]:
    """Return saved checkpoint imports for the swing overview chart."""
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
    except (TypeError, json.JSONDecodeError):
        return []
    imports = extra.get("onform_screenshot_imports", []) if isinstance(extra, dict) else []
    history = []
    for item in imports:
        if not isinstance(item, dict) or not (isinstance(item.get("metrics"), dict) or isinstance(item.get("position_metrics"), dict)):
            continue
        history.append({
            "checkpoint": str(item.get("checkpoint_position") or "P7").upper(),
            "metrics": item.get("metrics", {}),
            "position_metrics": item.get("position_metrics", {}),
            "verified": bool(item.get("verified")),
        })
    return history


def _metric_float(value: Any) -> float | None:
    if value in (None, ""):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


async def _store_onform_screenshot(
    upload: UploadFile,
    *,
    session_id: str,
    analysis_id: str,
    slot: int,
) -> dict[str, Any]:
    content_type = (upload.content_type or "").lower()
    if content_type not in ALLOWED_SCREENSHOT_TYPES:
        raise HTTPException(415, "Use PNG, JPG/JPEG, or WEBP screenshots")

    data = await upload.read()
    if not data or len(data) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(413, "Each screenshot must be between 1 byte and 15 MB")

    suffix = ALLOWED_SCREENSHOT_TYPES[content_type]
    stored_name = f"{session_id}_{analysis_id}_s{slot}_{uuid4().hex}{suffix}"
    ONFORM_STORAGE.save_bytes(stored_name, data, content_type)
    return {
        "stored_filename": stored_name,
        "original_filename": upload.filename or f"onform-screenshot-{slot}",
        "content_type": content_type,
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }


def _store_onform_image_bytes(
    data: bytes,
    *,
    filename: str,
    content_type: str,
    session_id: str,
    analysis_id: str,
    label: str,
    position: str | None = None,
) -> dict[str, Any]:
    if content_type not in ALLOWED_SCREENSHOT_TYPES:
        raise HTTPException(415, "Use PNG, JPG/JPEG, or WEBP screenshots")
    if not data or len(data) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(413, "Each image must be between 1 byte and 15 MB")
    suffix = ALLOWED_SCREENSHOT_TYPES[content_type]
    safe_label = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")
    stored_name = f"{session_id}_{analysis_id}_{safe_label}_{uuid4().hex}{suffix}"
    ONFORM_STORAGE.save_bytes(stored_name, data, content_type)
    result = {
        "stored_filename": stored_name,
        "original_filename": filename,
        "content_type": content_type,
        "label": label,
        "kind": "p_position" if position else "kinematic_sequence",
        "sha256": hashlib.sha256(data).hexdigest(),
        "size_bytes": len(data),
    }
    if position:
        result["position"] = position
    return result


def _natural_filename_key(name: str) -> list[Any]:
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", name)]


@router.post("/{analysis_id}/workspace/onform-p-position-bundle", name="onform_p_position_bundle")
async def onform_p_position_bundle(
    analysis_id: str,
    bundle: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Unpack a variable set of one to ten Onform P-position captures."""
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    if not (bundle.filename or "").lower().endswith(".zip"):
        raise HTTPException(415, "Choose a ZIP file containing the Onform screenshots")
    archive_data = await bundle.read()
    if not archive_data or len(archive_data) > 120 * 1024 * 1024:
        raise HTTPException(413, "The ZIP must be smaller than 120 MB")

    image_exts = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp"}
    try:
        archive = zipfile.ZipFile(io.BytesIO(archive_data))
        entries = [
            item for item in archive.infolist()
            if not item.is_dir() and os.path.splitext(item.filename)[1].lower() in image_exts
        ]
        if not 1 <= len(entries) <= 10:
            raise HTTPException(422, "The ZIP must contain between one and ten Onform screenshots")
        if any(item.file_size > MAX_SCREENSHOT_BYTES for item in entries) or sum(item.file_size for item in entries) > 120 * 1024 * 1024:
            raise HTTPException(413, "A screenshot is over 15 MB or the extracted bundle is too large")
        images = [(item.filename, archive.read(item), image_exts[os.path.splitext(item.filename)[1].lower()]) for item in entries]
    except zipfile.BadZipFile as exc:
        raise HTTPException(422, "This ZIP file could not be opened") from exc

    # Each Onform image contains its P-position and kinematic-sequence data.
    positions = images

    named = []
    for item in positions:
        match = re.search(r"(?:^|[^a-z])p\s*[-_ ]?(10|[1-9])(?:[^0-9]|$)", os.path.basename(item[0]), re.I)
        named.append((item, int(match.group(1)) if match else None))
    named_numbers = [number for _, number in named]
    all_uniquely_labeled = all(number is not None for number in named_numbers) and len(set(named_numbers)) == len(named_numbers)
    if all_uniquely_labeled:
        ordered = sorted(named, key=lambda pair: pair[1])
    else:
        ordered = [(item, index) for index, item in enumerate(
            sorted(positions, key=lambda item: _natural_filename_key(os.path.basename(item[0]))), start=1
        )]

    created = []
    try:
        for (filename, data, content_type), position_number in ordered:
            label = f"P{position_number}"
            saved = _store_onform_image_bytes(data, filename=filename, content_type=content_type, session_id=analysis.session_id, analysis_id=analysis.id, label=label, position=label)
            saved["original_filename"] = label
            created.append(saved)
        try:
            extra = json.loads(analysis.extra_metrics_json or "{}")
            if not isinstance(extra, dict): extra = {}
        except (TypeError, json.JSONDecodeError):
            extra = {}
        imports = extra.setdefault("onform_screenshot_imports", [])
        imports.append({
            "phase": "5.2.8",
            "status": "position_bundle_saved",
            "screenshots": created,
            "position_metrics": {},
            "metrics": {},
            "kinematic_sequence": {},
            "verified": False,
        })
        analysis.extra_metrics_json = json.dumps(extra)
        db.commit()
    except Exception:
        db.rollback()
        for item in created:
            ONFORM_STORAGE.delete(item["stored_filename"])
        raise
    refreshed = get_analysis(db, analysis.id) or analysis
    return {"ok": True, "saved_import": _latest_onform_import(refreshed)}


@router.post("/{analysis_id}/workspace/onform-p-position-delete", name="onform_p_position_delete")
def onform_p_position_delete(
    analysis_id: str,
    position: str = Form(...),
    db: Session = Depends(get_db),
):
    """Delete one P-position image and close the numbering gap in the saved set."""
    position = position.strip().upper()
    if not re.fullmatch(r"P(?:[1-9]|10)", position):
        raise HTTPException(422, "Choose a P-position from P1 through P10")
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
    except (TypeError, json.JSONDecodeError):
        extra = {}
    imports = extra.get("onform_screenshot_imports", []) if isinstance(extra, dict) else []
    if not imports or not isinstance(imports[-1], dict):
        raise HTTPException(404, "No P-position screenshot set is saved")
    saved_import = imports[-1]
    screenshots = saved_import.get("screenshots", [])
    p_screenshots = [
        entry for entry in screenshots
        if isinstance(entry, dict) and re.fullmatch(r"P(?:[1-9]|10)", str(entry.get("position", "")).upper())
    ]
    ordered = sorted(p_screenshots, key=lambda entry: int(str(entry["position"])[1:]))
    deleted = next((entry for entry in ordered if str(entry["position"]).upper() == position), None)
    if deleted is None:
        raise HTTPException(404, f"{position} screenshot was not found")

    stored_name = str(deleted.get("stored_filename") or "")
    if stored_name and Path(stored_name).name == stored_name and stored_name.startswith(f"{analysis.session_id}_{analysis.id}_"):
        ONFORM_STORAGE.delete(stored_name)
    screenshot_id = deleted.get("session_screenshot_id")
    screenshot = db.get(SessionScreenshot, str(screenshot_id)) if screenshot_id else None
    if screenshot and screenshot.session_id == analysis.session_id:
        db.delete(screenshot)
    elif deleted.get("original_filename"):
        candidates = db.scalars(select(SessionScreenshot).where(
            SessionScreenshot.session_id == analysis.session_id,
        ).order_by(SessionScreenshot.created_at.desc())).all()
        for candidate in candidates:
            if Path(candidate.original_filename or "").stem.upper() == position:
                db.delete(candidate)

    old_metrics = saved_import.get("position_metrics")
    old_metrics = old_metrics if isinstance(old_metrics, dict) else {}
    old_sequence = saved_import.get("kinematic_sequence")
    old_sequence = old_sequence if isinstance(old_sequence, dict) else {}
    old_sequence_text = old_sequence.get("ocr_text_by_position")
    old_sequence_text = old_sequence_text if isinstance(old_sequence_text, dict) else {}

    renumbered = []
    new_metrics = {key: value for key, value in old_metrics.items() if not re.fullmatch(r"P(?:[1-9]|10)", str(key).upper())}
    new_sequence_text = {key: value for key, value in old_sequence_text.items() if not re.fullmatch(r"P(?:[1-9]|10)", str(key).upper())}
    for number, entry in enumerate((item for item in ordered if item is not deleted), start=1):
        old_position = str(entry.get("position", "")).upper()
        new_position = f"P{number}"
        updated = dict(entry)
        updated["position"] = new_position
        if "label" in updated:
            updated["label"] = new_position
        renumbered.append(updated)
        if old_position in old_metrics:
            new_metrics[new_position] = old_metrics[old_position]
        if old_position in old_sequence_text:
            new_sequence_text[new_position] = old_sequence_text[old_position]

    other_screenshots = [entry for entry in screenshots if entry not in p_screenshots]
    saved_import["screenshots"] = renumbered + other_screenshots
    saved_import["position_metrics"] = new_metrics
    old_sequence["ocr_text_by_position"] = new_sequence_text
    saved_import["kinematic_sequence"] = old_sequence
    saved_import["verified"] = False
    saved_import["status"] = "position_metrics_review"

    # Keep checkpoint records aligned with the newly numbered screenshot set.
    for number in range(1, 11):
        checkpoint = db.scalar(select(SwingCheckpoint).where(
            SwingCheckpoint.analysis_id == analysis.id,
            SwingCheckpoint.position == f"P{number}",
        ))
        if checkpoint and checkpoint.measurement_source == "Onform Screenshot OCR":
            for field in CHECKPOINT_SCREENSHOT_FIELDS:
                setattr(checkpoint, field, None)
            try:
                checkpoint_extra = json.loads(checkpoint.extra_metrics_json or "{}")
            except (TypeError, json.JSONDecodeError):
                checkpoint_extra = {}
            if isinstance(checkpoint_extra, dict):
                checkpoint_extra.pop("onform_metrics", None)
                checkpoint.extra_metrics_json = json.dumps(checkpoint_extra)
            checkpoint.measurement_source = "Manual"
            checkpoint.confidence = None

    for number in range(1, len(renumbered) + 1):
        checkpoint = db.scalar(select(SwingCheckpoint).where(
            SwingCheckpoint.analysis_id == analysis.id,
            SwingCheckpoint.position == f"P{number}",
        ))
        values = new_metrics.get(f"P{number}")
        if checkpoint is None or not isinstance(values, dict):
            continue
        for field in CHECKPOINT_SCREENSHOT_FIELDS:
            value = _metric_float(values.get(field))
            if value is not None:
                setattr(checkpoint, field, value)
        try:
            checkpoint_extra = json.loads(checkpoint.extra_metrics_json or "{}")
            if not isinstance(checkpoint_extra, dict):
                checkpoint_extra = {}
        except (TypeError, json.JSONDecodeError):
            checkpoint_extra = {}
        checkpoint_extra["onform_metrics"] = values
        checkpoint.extra_metrics_json = json.dumps(checkpoint_extra)
        checkpoint.measurement_source = "Onform Screenshot OCR"
        checkpoint.confidence = 1.0

    analysis.extra_metrics_json = json.dumps(extra)
    db.commit()
    return RedirectResponse(f"/swing-analysis/{analysis_id}/coaching", status_code=303, headers={"Cache-Control": "no-store"})

@router.post("/{analysis_id}/workspace/onform-p-position-clear", name="onform_p_position_clear")
def onform_p_position_clear(
    analysis_id: str,
    db: Session = Depends(get_db),
):
    """Clear the current P-position screenshot set so a new ZIP can be imported."""
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
    except (TypeError, json.JSONDecodeError):
        extra = {}
    imports = extra.get("onform_screenshot_imports", []) if isinstance(extra, dict) else []
    if not imports or not isinstance(imports[-1], dict):
        raise HTTPException(404, "No P-position screenshot set is saved")
    saved_import = imports[-1]
    screenshots = saved_import.get("screenshots", [])
    p_screenshots = [entry for entry in screenshots if isinstance(entry, dict) and re.fullmatch(r"P(?:[1-9]|10)", str(entry.get("position", "")).upper())]
    if not p_screenshots:
        raise HTTPException(404, "No P-position screenshots are saved")

    for item in p_screenshots:
        stored_name = str(item.get("stored_filename") or "")
        if stored_name and Path(stored_name).name == stored_name and stored_name.startswith(f"{analysis.session_id}_{analysis.id}_"):
            ONFORM_STORAGE.delete(stored_name)

    # Older ZIP imports may also have copied P-position images into the session gallery.
    legacy_rows = db.scalars(select(SessionScreenshot).where(
        SessionScreenshot.session_id == analysis.session_id,
    )).all()
    for row in legacy_rows:
        if re.fullmatch(r"P(?:[1-9]|10)(?:\.(?:png|jpe?g|webp))?", row.original_filename or "", re.IGNORECASE):
            db.delete(row)

    for position_number in range(1, 11):
        checkpoint = db.scalar(select(SwingCheckpoint).where(
            SwingCheckpoint.analysis_id == analysis.id,
            SwingCheckpoint.position == f"P{position_number}",
        ))
        if checkpoint and checkpoint.measurement_source == "Onform Screenshot OCR":
            for field in CHECKPOINT_SCREENSHOT_FIELDS:
                setattr(checkpoint, field, None)
            try:
                checkpoint_extra = json.loads(checkpoint.extra_metrics_json or "{}")
            except (TypeError, json.JSONDecodeError):
                checkpoint_extra = {}
            if isinstance(checkpoint_extra, dict):
                checkpoint_extra.pop("onform_metrics", None)
                checkpoint.extra_metrics_json = json.dumps(checkpoint_extra)
            checkpoint.measurement_source = "Manual"
            checkpoint.confidence = None

    saved_import["screenshots"] = []
    saved_import["position_metrics"] = {}
    saved_import["kinematic_sequence"] = {}
    saved_import["verified"] = False
    saved_import["status"] = "position_bundle_cleared"
    analysis.extra_metrics_json = json.dumps(extra)
    db.commit()
    return RedirectResponse(f"/swing-analysis/{analysis_id}/coaching", status_code=303)


@router.post("/{analysis_id}/workspace/onform-p-position-metrics", name="onform_p_position_metrics")
async def onform_p_position_metrics(
    analysis_id: str,
    position_metrics_json: str = Form("{}"),
    position_sequence_text_json: str = Form("{}"),
    verified: str = Form("false"),
    db: Session = Depends(get_db),
):
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    try:
        position_metrics = json.loads(position_metrics_json or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "Invalid P-position metrics") from exc
    if not isinstance(position_metrics, dict):
        raise HTTPException(422, "P-position metrics must be an object")
    try:
        position_sequence_text = json.loads(position_sequence_text_json or "{}")
    except json.JSONDecodeError:
        position_sequence_text = {}
    if not isinstance(position_sequence_text, dict):
        position_sequence_text = {}
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
        imports = extra.get("onform_screenshot_imports", [])
        if not imports or imports[-1].get("status") not in ("position_bundle_saved", "position_metrics_review", "position_metrics_verified"):
            raise HTTPException(409, "Upload a P-position screenshot bundle first")
        item = imports[-1]
        item["position_metrics"] = position_metrics
        item["kinematic_sequence"] = {
            "ocr_text_by_position": {
                f"P{i}": str(position_sequence_text.get(f"P{i}") or "")[:12000]
                for i in range(1, 11)
            }
        }
        is_verified = verified.lower() == "true"
        item["verified"] = is_verified
        item["status"] = "position_metrics_verified" if is_verified else "position_metrics_review"
        if is_verified:
            for position in (f"P{i}" for i in range(1, 11)):
                values = position_metrics.get(position)
                if not isinstance(values, dict):
                    continue
                checkpoint = db.scalar(select(SwingCheckpoint).where(SwingCheckpoint.analysis_id == analysis.id, SwingCheckpoint.position == position))
                if checkpoint is None:
                    continue
                for field in CHECKPOINT_SCREENSHOT_FIELDS:
                    value = _metric_float(values.get(field))
                    if value is not None:
                        setattr(checkpoint, field, value)
                try:
                    checkpoint_extra = json.loads(checkpoint.extra_metrics_json or "{}")
                    if not isinstance(checkpoint_extra, dict): checkpoint_extra = {}
                except (TypeError, json.JSONDecodeError):
                    checkpoint_extra = {}
                checkpoint_extra["onform_metrics"] = values
                checkpoint.extra_metrics_json = json.dumps(checkpoint_extra)
                checkpoint.measurement_source = "Onform Screenshot OCR"
                checkpoint.confidence = 1.0
        analysis.extra_metrics_json = json.dumps(extra)
        db.commit()
    except Exception:
        db.rollback()
        raise
    refreshed = get_analysis(db, analysis.id) or analysis
    return {"ok": True, "saved_import": _latest_onform_import(refreshed)}


@router.post("/{analysis_id}/workspace/onform-screenshot", name="onform_screenshot_import")
async def onform_screenshot_import(
    analysis_id: str,
    screenshot_1: UploadFile | None = File(None),
    screenshot_2: UploadFile | None = File(None),
    screenshot_3: UploadFile | None = File(None),
    metrics_json: str = Form("{}"),
    sequence_json: str = Form("{}"),
    shot_id: str = Form(""),
    checkpoint_position: str = Form("P7"),
    verified: str = Form("false"),
    ocr_text_1: str = Form(""),
    ocr_text_2: str = Form(""),
    ocr_text_3: str = Form(""),
    conflicts_json: str = Form("[]"),
    db: Session = Depends(get_db),
):
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")

    is_verified = verified.lower() == "true"

    try:
        metrics = json.loads(metrics_json or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "Invalid screenshot metrics") from exc
    if not isinstance(metrics, dict):
        raise HTTPException(422, "Screenshot metrics must be an object")

    try:
        sequence = json.loads(sequence_json or "{}")
    except json.JSONDecodeError as exc:
        raise HTTPException(422, "Invalid kinematic sequence data") from exc
    if not isinstance(sequence, dict):
        raise HTTPException(422, "Kinematic sequence data must be an object")

    try:
        conflicts = json.loads(conflicts_json or "[]")
    except json.JSONDecodeError:
        conflicts = []
    if not isinstance(conflicts, list):
        conflicts = []

    previous = _latest_onform_import(analysis) or {}
    previous_screens = {
        int(item.get("slot")): item
        for item in (previous.get("screenshots") or [])
        if isinstance(item, dict) and item.get("slot")
    }

    stored: list[dict[str, Any]] = []
    newly_stored: list[dict[str, Any]] = []
    evidence_committed = False
    try:
        uploads = {1: screenshot_1, 2: screenshot_2, 3: screenshot_3}
        for slot in (1, 2, 3):
            upload = uploads[slot]
            if upload is not None and upload.filename:
                item = await _store_onform_screenshot(
                    upload,
                    session_id=analysis.session_id,
                    analysis_id=analysis.id,
                    slot=slot,
                )
                stored.append(item)
                newly_stored.append(item)
                continue

            previous_item = previous_screens.get(slot)
            if previous_item and previous_item.get("available"):
                stored.append({
                    "stored_filename": previous_item["stored_filename"],
                    "original_filename": previous_item.get(
                        "original_filename", f"onform-screenshot-{slot}"
                    ),
                    "content_type": previous_item.get("content_type", "image/png"),
                    **{key: previous_item[key] for key in ("sha256", "size_bytes")
                       if key in previous_item},
                })
                continue

            if slot in (1, 2):
                raise HTTPException(
                    422,
                    "Choose Onform screenshots 1 and 2, or save them once before reusing evidence.",
                )

        # Evidence is saved immediately after extraction. Coach verification
        # is required only before committing metrics to Shot/Checkpoint data.
        if not is_verified:
            try:
                extra = json.loads(analysis.extra_metrics_json or "{}")
                if not isinstance(extra, dict):
                    extra = {}
            except (TypeError, json.JSONDecodeError):
                extra = {}

            imports = extra.setdefault("onform_screenshot_imports", [])
            imports.append({
                "phase": "5.2.7G",
                "status": "evidence_saved",
                "screenshots": stored,
                "shot_id": None,
                "checkpoint_position": checkpoint_position.upper().strip() or "P7",
                "verified": False,
                "metrics": metrics,
                "kinematic_sequence": sequence,
                "conflicts_at_extraction": conflicts,
                "ocr_text": {
                    "screenshot_1": ocr_text_1[:12000],
                    "screenshot_2": ocr_text_2[:12000],
                    "screenshot_3": ocr_text_3[:12000],
                },
            })
            analysis.extra_metrics_json = json.dumps(extra)
            db.commit()
            evidence_committed = True

            refreshed = get_analysis(db, analysis.id) or analysis
            return {
                "ok": True,
                "evidence_saved": True,
                "verified": False,
                "analysis": analysis_to_dict(refreshed),
                "saved_import": _latest_onform_import(refreshed),
            }

        selected_shot = None

        if shot_id == "__new__":
            existing_numbers = db.scalars(
                select(Shot.shot_number).where(
                    Shot.session_id == analysis.session_id
                )
            ).all()
            next_shot_number = (
                max(
                    [
                        int(number)
                        for number in existing_numbers
                        if number is not None
                    ],
                    default=0,
                )
                + 1
            )

            selected_shot = Shot(
                id=str(uuid4()),
                session_id=analysis.session_id,
                student_id=analysis.student_id,
                shot_number=next_shot_number,
                club="",
                shot_shape="",
                source="Onform Screenshot",
                included=True,
                raw_signature="",
            )
            db.add(selected_shot)
            analysis.shot_id = selected_shot.id

        elif shot_id:
            selected_shot = db.get(Shot, shot_id)
            if selected_shot is None or selected_shot.session_id != analysis.session_id:
                raise HTTPException(400, "Selected Shot Table record does not belong to this session")
            analysis.shot_id = selected_shot.id

        if selected_shot is not None:
            for field in SHOT_SCREENSHOT_FIELDS:
                value = _metric_float(metrics.get(field))
                if value is not None:
                    setattr(selected_shot, field, value)

            club = str(metrics.get("club") or "").strip()
            if club:
                selected_shot.club = club

            # If the screenshots provide both speeds but not Smash,
            # calculate it for the Shot Table without overwriting a
            # coach-verified screenshot value.
            if selected_shot.smash_factor is None:
                ball_speed = _metric_float(metrics.get("ball_speed"))
                club_speed = _metric_float(metrics.get("club_speed"))
                if (
                    ball_speed is not None
                    and club_speed is not None
                    and club_speed > 0
                ):
                    selected_shot.smash_factor = round(
                        ball_speed / club_speed,
                        3,
                    )

            selected_shot.source = "Onform Screenshot"

        checkpoint_position = checkpoint_position.upper().strip() or "P7"
        checkpoint = db.scalar(
            select(SwingCheckpoint).where(
                SwingCheckpoint.analysis_id == analysis.id,
                SwingCheckpoint.position == checkpoint_position,
            )
        )
        if checkpoint is not None:
            for field in CHECKPOINT_SCREENSHOT_FIELDS:
                value = _metric_float(metrics.get(field))
                if value is not None:
                    setattr(checkpoint, field, value)
            checkpoint.measurement_source = "Onform Screenshot"
            checkpoint.confidence = 1.0

        for field in ANALYSIS_SCREENSHOT_FIELDS:
            value = _metric_float(metrics.get(field))
            if value is not None:
                setattr(analysis, field, value)

        try:
            extra = json.loads(analysis.extra_metrics_json or "{}")
            if not isinstance(extra, dict):
                extra = {}
        except (TypeError, json.JSONDecodeError):
            extra = {}

        imports = extra.setdefault("onform_screenshot_imports", [])
        imports.append({
            "phase": "5.2.7G",
            "status": "verified_committed",
            "screenshots": stored,
            "shot_id": selected_shot.id if selected_shot else None,
            "checkpoint_position": checkpoint_position,
            "verified": True,
            "metrics": metrics,
            "kinematic_sequence": sequence,
            "conflicts_at_extraction": conflicts,
            "ocr_text": {
                "screenshot_1": ocr_text_1[:12000],
                "screenshot_2": ocr_text_2[:12000],
                "screenshot_3": ocr_text_3[:12000],
            },
        })
        analysis.extra_metrics_json = json.dumps(extra)
        db.commit()
        evidence_committed = True
    except Exception:
        db.rollback()
        # A failed availability check while building the response must not
        # delete evidence that the database has already committed.
        if not evidence_committed:
            for item in newly_stored:
                ONFORM_STORAGE.delete(item["stored_filename"])
        raise

    refreshed = get_analysis(db, analysis.id) or analysis
    return {
        "ok": True,
        "evidence_saved": True,
        "verified": True,
        "shot_committed": selected_shot is not None,
        "shot_id": selected_shot.id if selected_shot is not None else None,
        "analysis": analysis_to_dict(refreshed),
        "saved_import": _latest_onform_import(refreshed),
        "screenshot_urls": [
            f"/swing-analysis/{analysis.id}/workspace/onform-screenshot/{item['stored_filename']}"
            for item in stored
        ],
    }


@router.post("/{analysis_id}/workspace/lesson-evidence")
async def save_lesson_evidence(
    analysis_id: str, request: Request, screenshot: UploadFile = File(...),
    kind: str = Form(...), ocr_text: str = Form("", max_length=12000), position: str = Form(""), seconds: float | None = Form(None),
    db: Session = Depends(get_db),
):
    from app.intake.portal import Clip, IntakeLesson, OnformConsent
    from app.intake.provision import ORIGIN
    from app.routers.auth import public_origin, same_origin_mutation
    from math import isfinite
    if not getattr(request.state, "golf_owner", None) or public_origin() != ORIGIN or not same_origin_mutation(request):
        raise HTTPException(403, "Coach authorization required")
    if kind not in {"overlay", "numerical"} or (position and position not in dict(P_POSITIONS)):
        raise HTTPException(422, "Invalid evidence type or swing position")
    if seconds is not None and (not isfinite(seconds) or seconds < 0):
        raise HTTPException(422, "Invalid video timestamp")
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    analysis = get_analysis(db, analysis_id)
    if not analysis:
        raise HTTPException(404, "Analysis unavailable")
    scope = db.execute(select(SessionVideo, IntakeLesson.id)
        .join(Clip, Clip.video == SessionVideo.id)
        .join(IntakeLesson, IntakeLesson.id == Clip.lesson)
        .join(OnformConsent, OnformConsent.lesson == IntakeLesson.id)
        .join(CoachingSession, CoachingSession.id == IntakeLesson.session_id)
        .where(SessionVideo.id == analysis.original_video_id,
               SessionVideo.session_id == analysis.session_id, IntakeLesson.session_id == analysis.session_id,
               CoachingSession.student_id == analysis.student_id, SessionVideo.student_id == analysis.student_id,
               IntakeLesson.submitted.is_(True))).first()
    if not scope:
        raise HTTPException(404, "Consented lesson clip unavailable")
    video, ref = scope
    extra = json.loads(analysis.extra_metrics_json or "{}")
    evidence = extra.setdefault("lesson_onform_evidence", [])
    data = await screenshot.read(MAX_SCREENSHOT_BYTES + 1)
    if not data or len(data) > MAX_SCREENSHOT_BYTES:
        raise HTTPException(413, "Screenshot must be between 1 byte and 15 MB")
    digest = hashlib.sha256(data).hexdigest()
    item = next((record for record in evidence if record["sha256"] == digest), None)
    created = None
    if item is None:
        created = _store_onform_image_bytes(data, filename=screenshot.filename or "screenshot",
            content_type=screenshot.content_type or "", session_id=analysis.session_id,
            analysis_id=analysis.id, label=kind)
        item = {**created, "ocr_text":ocr_text, "lesson_id":ref, "video_id":video.id, "analysis_id":analysis.id,
                "student_id":analysis.student_id, "session_id":analysis.session_id, "view":video.camera_view}
        evidence.append(item)
    metadata = dict(kind=kind, position=position or None, seconds=seconds)
    if item.get("reviews") and any(item.get(k) != v for k,v in metadata.items()):
        item["reviews"][-1]["approved"] = False
    item.update(metadata)
    analysis.extra_metrics_json = json.dumps(extra)
    try:
        db.commit()
    except Exception:
        db.rollback()
        if created:
            ONFORM_STORAGE.delete(created["stored_filename"])
        raise
    return RedirectResponse(f"/swing-analysis/{analysis.id}/coaching#lesson-evidence", status_code=303)


@router.post("/{analysis_id}/workspace/lesson-review")
def review_lesson_evidence(
    request: Request, analysis_id: str, source: str = Form(...), action: str = Form(...),
    observation: str = Form(""), problem: str = Form(""), drill: str = Form(""),
    raw: str = Form(""), units: str = Form(""), corrected: str = Form(""),
    pattern: str = Form(""), handedness: str = Form(""), club: str = Form(""),
    confidence: str = Form("unknown"), basis: str = Form("unknown"), db: Session = Depends(get_db),
):
    from app.intake.provision import ORIGIN
    from app.routers.auth import public_origin, same_origin_mutation
    if not getattr(request.state, "golf_owner", None) or public_origin() != ORIGIN or not same_origin_mutation(request):
        raise HTTPException(403, "Coach authorization required")
    db.connection().exec_driver_sql("BEGIN IMMEDIATE")
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404)
    extra = json.loads(analysis.extra_metrics_json or "{}")
    item = next((entry for entry in extra.get("lesson_onform_evidence", [])
                 if entry["sha256"] == source and entry["student_id"] == analysis.student_id
                 and entry["video_id"] == analysis.original_video_id and entry["session_id"] == analysis.session_id), None)
    if not item:
        raise HTTPException(404, "Source screenshot unavailable")
    reviews = item.setdefault("reviews", [])
    if action == "approve":
        if not reviews or not all(reviews[-1].get(field) for field in ("observation","problem","drill")):
            raise HTTPException(409, "Review the observation, swing problem and drill before approval")
        reviews[-1]["approved"] = True
    elif action == "draft":
        if basis not in {"measured","estimated","unknown"} or confidence not in {"high","medium","low","unknown"}:
            raise HTTPException(422, "Invalid measurement provenance")
        draft = dict(raw=raw, units=units, corrected=corrected, basis=basis, confidence=confidence,
                     observation=observation, problem=problem, drill=drill, approved=False)
        if pattern:
            from app.gcie.lesson_generator import PATTERNS, generate
            if pattern not in PATTERNS or handedness not in {"left","right"} or not club.strip():
                raise HTTPException(422, "Select observed flight, handedness and club for a GCIE draft")
            draft.update(pattern=pattern, handedness=handedness, club=club,
                         gcie_draft=generate(pattern, handedness, club, observation, evidence={
                             **draft, 'sha256': item['sha256'], 'position': item.get('position')}))
        if not reviews or {k:v for k,v in reviews[-1].items() if k != "approved"} != {k:v for k,v in draft.items() if k != "approved"}:
            reviews.append(draft)
    else:
        raise HTTPException(422, "Invalid review action")
    analysis.extra_metrics_json = json.dumps(extra)
    db.commit()
    return RedirectResponse(f"/swing-analysis/{analysis.id}/coaching#lesson-evidence", status_code=303)


@router.get("/{analysis_id}/workspace/onform-screenshot/{stored_name}", name="onform_screenshot_evidence")
def onform_screenshot_evidence(
    request: Request,
    analysis_id: str,
    stored_name: str,
    db: Session = Depends(get_db),
):
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    if Path(stored_name).name != stored_name or not stored_name.startswith(f"{analysis.session_id}_{analysis.id}_"):
        raise HTTPException(404, "Screenshot not found")
    return ONFORM_STORAGE.response(request, stored_name)


@router.get("/{analysis_id}/processing-results")
def processing_results(request: Request, analysis_id: str, db: Session = Depends(get_db)):
    from fastapi.responses import JSONResponse
    from app.services.video_queue_config import development_queue
    from app.services.video_analysis_read import read_results
    if not getattr(request.state, "golf_owner", None):
        raise HTTPException(403, "Coach authorization required")
    if os.getenv("RENDER_SERVICE_NAME") != "golf-coach-pr31-r2-dev":
        raise HTTPException(404, "Not available")
    analysis = get_analysis(db, analysis_id)
    if analysis is None:
        raise HTTPException(404, "Swing analysis not found")
    session = db.get(CoachingSession, analysis.session_id)
    if session is None or session.student_id != analysis.student_id:
        raise HTTPException(404, "Session not found")
    videos = db.scalars(select(SessionVideo).where(
        SessionVideo.student_id == analysis.student_id,
        SessionVideo.session_id == analysis.session_id,
        SessionVideo.video_type == "original_swing",
        SessionVideo.source != OBSERVATION_ONLY_SOURCE)).all()
    return JSONResponse({"videos":read_results(development_queue(),analysis.student_id,
        analysis.session_id,videos)},headers={"Cache-Control":"no-store"})


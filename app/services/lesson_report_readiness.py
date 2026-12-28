"""Read-only readiness checks for the persisted Onform lesson evidence.

This checks the evidence records currently written by the workspace. It does
not certify physical file availability, frame detection, or coach release.
"""
from __future__ import annotations

import json
from typing import Any


def assess_lesson_evidence(analysis: Any, lesson_id: str) -> dict:
    """Return scoped review state without changing the analysis or its evidence."""
    try:
        extra = json.loads(analysis.extra_metrics_json or "{}")
    except (TypeError, ValueError):
        extra = {}
    records = extra.get("lesson_onform_evidence", []) if isinstance(extra, dict) else []
    if not isinstance(records, list):
        records = []
    scope = {
        "analysis_id": analysis.id,
        "student_id": analysis.student_id,
        "session_id": analysis.session_id,
        "video_id": analysis.original_video_id,
        "lesson_id": lesson_id,
    }
    approved = []
    pending = []
    for record in records:
        if not isinstance(record, dict) or not all(
            value is not None and record.get(key) == value for key, value in scope.items()
        ):
            continue
        if record.get("kind") not in {"overlay", "numerical"} or not record.get("sha256") or not record.get("stored_filename"):
            continue
        reviews = record.get("reviews")
        latest = reviews[-1] if isinstance(reviews, list) and reviews else None
        reviewed = isinstance(latest, dict) and latest.get("approved") is True and all(
            isinstance(latest.get(field), str) and latest[field].strip()
            for field in ("observation", "problem", "drill")
        )
        (approved if reviewed else pending).append(record["sha256"])
    blockers = []
    if not approved:
        blockers.append("No approved evidence for this lesson and source video.")
    if pending:
        blockers.append("Some evidence still needs coach review.")
    return {
        "scope": scope,
        "approved_sources": approved,
        "pending_sources": pending,
        "evidence_review_complete": not blockers,
        "blockers": blockers,
    }

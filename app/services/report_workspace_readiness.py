"""Pure readiness evaluation. Evidence values are never synthesized."""
import json

POSITIONS = tuple(f"P{i}" for i in range(1, 11))
KINDS = {"frame", "composite", "student_ks", "els_ks", "report_pdf"}


def details_of(workspace):
    try:
        data = json.loads(workspace.details_json or "{}")
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}


def assess(workspace, assets, *, club="", view="", original_count=0, onform_count=0,
           screenshot_count=0, legacy_reviews_complete=False, fingerprint=None):
    details = details_of(workspace) if workspace else {}
    assets = list(assets)
    issues = []
    rows = []

    def row(label, state, note=""):
        rows.append(dict(label=label, state=state, note=note))
        if state in {"Missing", "Invalid", "Unverified"}:
            issues.append(label)

    def approved(kind):
        return [a for a in assets if a.kind == kind and a.processing_status == "approved"
                and a.approved_at and a.storage_name]

    row("Student and lesson", "Available" if workspace and workspace.student_id and workspace.session_id else "Missing")
    row("Club", "Available" if club.strip() else "Missing")
    row("Swing view", "Available" if view.lower().replace("-", "").replace(" ", "") in
        {"faceon", "downtheline", "dtl", "fo"} else "Missing")
    row("Original videos", "Available" if original_count else "Missing", str(original_count))
    row("Onform videos", "Available" if onform_count else "Optional", str(onform_count))
    row("Onform screenshots", "Available" if screenshot_count else "Optional", str(screenshot_count))
    for position in POSITIONS:
        frame = [a for a in assets if a.kind == "frame" and a.position == position]
        decision = details.get("unavailable", {}).get(position) if isinstance(details.get("unavailable"), dict) else None
        if any(a in approved("frame") for a in frame):
            row(position, "Available")
        elif any(not a.storage_name for a in frame):
            row(position, "Invalid", "Stored file is unavailable.")
        elif frame:
            row(position, "Unverified")
        elif isinstance(decision, str) and decision.strip():
            row(position, "Unavailable reviewed", decision)
        else:
            row(position, "Missing")
    for kind, label in (("composite", "P1–P10 composite"), ("student_ks", "Student KS"),
                        ("els_ks", "Ernie Els KS reference")):
        matches = [a for a in assets if a.kind == kind and
                   (kind != "student_ks" or a.content_type.startswith("image/"))]
        valid = [a for a in approved(kind) if a in matches]
        if kind == "els_ks":
            valid = [a for a in valid if a.reference_version]
        decision = details.get("unavailable", {}).get(kind) if isinstance(details.get("unavailable"), dict) else None
        row(label, "Available" if valid else "Invalid" if any(not a.storage_name for a in matches) else "Unverified" if matches else
            "Unavailable reviewed" if isinstance(decision, str) and decision.strip() else "Missing")
    structured = [a for a in assets if a.kind == "student_ks" and a.content_type == "application/json"]
    row("Structured student KS", "Available" if any(a in approved("student_ks") for a in structured)
        else "Optional", str(len(structured)))
    analysis = details.get("analysis", {})
    analysis = analysis if isinstance(analysis, dict) else {}
    analysis_ok = all(isinstance(analysis.get(k), str) and analysis[k].strip()
                      for k in ("observations", "comparison")) and analysis.get("reviewed") is True
    drills = details.get("drills", [])
    drills_ok = isinstance(drills, list) and len(drills) == 5 and all(
        isinstance(d, dict) and all(isinstance(d.get(k), str) and d[k].strip()
                                    for k in ("name", "setup", "action", "success", "dosage"))
        for d in drills) and details.get("drills_reviewed") is True
    asset_issues = bool(issues)
    row("Coaching analysis", "Available" if analysis_ok else "Unverified" if analysis else "Missing")
    row("Five improvement drills", "Available" if drills_ok else "Unverified" if drills else "Missing")
    ready = not issues
    reports = sorted((a for a in assets if a.kind == "report_pdf" and
                      a.input_revision == (workspace.revision if workspace else -1)
                      and a.input_fingerprint == fingerprint),
                     key=lambda a: a.report_version or 0)
    latest = reports[-1] if reports else None
    if asset_issues:
        state = "Awaiting Assets"
    elif not any(analysis.get(k) for k in ("observations", "comparison")) and not drills:
        state = "Ready for Analysis"
    elif not ready:
        state = "Analysis Pending"
    elif latest and workspace.approved_asset_id == latest.id and workspace.approved_at:
        state = "Coach Approved"
    elif latest:
        state = "Report Generated"
    else:
        state = "Ready for Report"
    return dict(state=state, rows=rows, missing=issues, ready_for_report=ready,
                latest_report=latest, legacy_reviews_complete=legacy_reviews_complete)

"""Validation primitives for future owner-only persistence services."""
import math
from app.models import Student, CoachingSession
from app.gcie.diagnostic_models import DiagnosticAssessment, DiagnosticProtocol

def validate_association(db, student_id, session_id=None):
    if db.get(Student, student_id) is None:
        raise ValueError("Unknown student")
    if session_id is not None:
        session = db.get(CoachingSession, session_id)
        if session is None or session.student_id != student_id:
            raise ValueError("Session does not belong to student")

def number(value, low, high):
    if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value) or not low <= value <= high:
        raise ValueError("Invalid numeric measurement")
    return value

def validate_evidence(db, assessment_id, kind, origin, source, payload, protocol_id=None):
    assessment = db.get(DiagnosticAssessment, assessment_id)
    if assessment is None or assessment.status != "draft":
        raise ValueError("Only existing draft assessments may be edited")
    validate_association(db, assessment.student_id, assessment.session_id)
    if kind not in {"intake","ball_flight","impact","checkpoint","screen","breakout","intervention","outcome"}:
        raise ValueError("Unknown evidence kind")
    if origin not in {"reported","observed","measured","estimated","calculated","unavailable"}:
        raise ValueError("Unknown evidence origin")
    if not isinstance(source,str) or not source.strip() or len(source)>500 or not isinstance(payload,dict):
        raise ValueError("Evidence requires source and object payload")
    if origin == "unavailable" and payload:
        raise ValueError("Unavailable evidence must not contain measurements")
    validate_payload_shape(kind, origin, payload)
    if forbidden_claim(payload):
        raise ValueError("Unverified score or diagnosis not accepted")
    if protocol_id is not None and db.get(DiagnosticProtocol,protocol_id) is None:
        raise ValueError("Unknown protocol")
    if kind in {"screen","breakout"}:
        if payload.get("classification","untested") not in {"pass","minor","major","untested","pain_stop"}:
            raise ValueError("Invalid local classification")
        if "pain" in payload and not isinstance(payload["pain"],bool):
            raise ValueError("Pain must be boolean")
        if payload.get("pain") and payload.get("classification") != "pain_stop":
            raise ValueError("Pain requires stop classification")
        for key in ("left_deg","right_deg"):
            if key in payload:
                number(payload[key],-360,360)
                if payload.get("unit") != "deg":
                    raise ValueError("Angle requires degrees")
    if origin != "unavailable" and kind == "checkpoint" and payload.get("position") not in {f"P{i}" for i in range(1,11)}:
        raise ValueError("Invalid P position")
    if kind == "impact":
        for key in ("club_speed_mph","ball_speed_mph"):
            if key in payload: number(payload[key],0,300)
        for key in ("path_deg","face_deg","aoa_deg","dynamic_loft_deg"):
            if key in payload: number(payload[key],-180,180)
        if "smash_factor" in payload:
            number(payload["smash_factor"],0,3)
        if "face_to_path_deg" in payload:
            number(payload["face_to_path_deg"],-360,360)
    if kind == "impact":
        if all(k in payload for k in ("club_speed_mph","ball_speed_mph","smash_factor")):
            if payload["club_speed_mph"] <= 0 or abs(payload["ball_speed_mph"]/payload["club_speed_mph"]-payload["smash_factor"]) > 0.02:
                raise ValueError("Inconsistent smash factor")
        if all(k in payload for k in ("path_deg","face_deg","face_to_path_deg")):
            if abs(payload["face_deg"]-payload["path_deg"]-payload["face_to_path_deg"]) > 0.1:
                raise ValueError("Inconsistent face-to-path")
    return assessment


def forbidden_claim(value):
    if isinstance(value,dict):
        return any(str(k).lower() in {"gfh","official_score","diagnosis","causal_claim"} or forbidden_claim(v) for k,v in value.items())
    if isinstance(value,list):
        return any(forbidden_claim(v) for v in value)
    return False


def validate_session_lesson(db, student_id, session_id, lesson_id):
    """Validate generated session lesson ownership; online intake lessons are separate."""
    from app.gcie.generated_models import SessionLesson
    validate_association(db,student_id,session_id)
    if not session_id or not lesson_id:
        raise ValueError("Session and lesson required")
    lesson=db.get(SessionLesson,lesson_id)
    if lesson is None or lesson.session_id != session_id:
        raise ValueError("Lesson does not belong to session")
    return lesson


# Version 1 provisional internal evidence contract, not official TPI scoring.
TEXT_FIELDS={
    "intake":{"goal","handedness","monitor","notes","primary_miss"},
    "ball_flight":{"start_direction","curvature","club","strike_location","notes"},
    "impact":{"club","notes"},
    "checkpoint":{"position","camera_view","video_id","notes"},
    "screen":{"screen_code","classification","unit","notes"},
    "breakout":{"screen_code","classification","unit","notes"},
    "intervention":{"instruction","exercise","drill","notes"},
    "outcome":{"metric","unit","notes"},
}
NUMERIC_FIELDS={
    "intake":{"handicap_index":(-10,54)},
    "impact":{"club_speed_mph":(0,300),"ball_speed_mph":(0,300),"path_deg":(-180,180),"face_deg":(-180,180),"aoa_deg":(-180,180),"dynamic_loft_deg":(-180,180),"smash_factor":(0,3),"face_to_path_deg":(-360,360),"spin_rate_rpm":(0,20000),"carry_yd":(0,500)},
    "checkpoint":{"frame":(0,1000000),"fps":(1,1000)},
    "screen":{"left_deg":(-360,360),"right_deg":(-360,360)},
    "breakout":{"left_deg":(-360,360),"right_deg":(-360,360)},
    "outcome":{"baseline":(-1000000,1000000),"followup":(-1000000,1000000)},
}
ENUM_FIELDS={"handedness":{"right","left","unknown"},"start_direction":{"left","straight","right","unknown"},"curvature":{"left","straight","right","unknown"},"camera_view":{"face_on","down_the_line","other"}}

def validate_payload_shape(kind,origin,payload):
    if origin=="unavailable":
        if payload: raise ValueError("Unavailable evidence must be empty")
        return
    if not payload:
        raise ValueError("Evidence payload required")
    texts=TEXT_FIELDS[kind]
    nums=NUMERIC_FIELDS.get(kind,{})
    bools={"pain"} if kind in {"screen","breakout"} else set()
    if set(payload)-texts-set(nums)-bools:
        raise ValueError("Unknown evidence field")
    for key,value in payload.items():
        if key in texts:
            if not isinstance(value,str) or not value.strip() or len(value)>4000:
                raise ValueError("Invalid text field")
            if key in ENUM_FIELDS and value not in ENUM_FIELDS[key]:
                raise ValueError("Invalid categorical field")
        elif key in nums:
            number(value,*nums[key])
            if key=="frame" and not isinstance(value,int):
                raise ValueError("Frame must be integer")
        elif not isinstance(value,bool):
            raise ValueError("Invalid boolean")
    if kind=="ball_flight" and not {"start_direction","curvature"}<=set(payload):
        raise ValueError("Start direction and curvature required")
    if kind=="outcome" and not {"metric","unit","baseline","followup"}<=set(payload):
        raise ValueError("Comparable outcome measurements required")

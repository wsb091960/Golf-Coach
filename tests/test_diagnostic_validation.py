import pytest
from types import SimpleNamespace
from app.models import Student, CoachingSession
from app.gcie.diagnostic_models import DiagnosticAssessment
from app.gcie.diagnostic_validation import validate_evidence, validate_association

class DB:
    def get(self, model, key):
        return {(Student,"s"):SimpleNamespace(),(CoachingSession,"wrong"):SimpleNamespace(student_id="other"),(DiagnosticAssessment,"a"):SimpleNamespace(status="draft",student_id="s",session_id=None),(DiagnosticAssessment,"approved"):SimpleNamespace(status="approved")}.get((model,key))

@pytest.mark.parametrize("kind,origin,payload",[
    ("screen","observed",{"pain":True,"classification":"pass"}),
    ("screen","observed",{"left_deg":30,"unit":"rad"}),
    ("screen","observed",{"gfh":12}),
    ("impact","measured",{"club_speed_mph":float("nan")}),
    ("impact","measured",{"ball_speed_mph":-1}),
    ("checkpoint","observed",{"position":"P11"}),
    ("impact","unavailable",{"club_speed_mph":90}),
    ("screen","observed",{"classification":"unknown"}),
])
def test_reject(kind,origin,payload):
    with pytest.raises(ValueError):
        validate_evidence(DB(),"a",kind,origin,"coach",payload)

def test_valid_screen():
    assert validate_evidence(DB(),"a","screen","observed","coach",{"left_deg":30,"right_deg":40,"unit":"deg","classification":"minor"}).status=="draft"

def test_wrong_session():
    with pytest.raises(ValueError):
        validate_association(DB(),"s","wrong")

def test_approved_immutable():
    with pytest.raises(ValueError):
        validate_evidence(DB(),"approved","impact","measured","coach",{})

@pytest.mark.parametrize("payload",[
    {"club_speed_mph":80,"ball_speed_mph":112,"smash_factor":1.8},
    {"club_speed_mph":0,"ball_speed_mph":0,"smash_factor":0},
    {"path_deg":4,"face_deg":2,"face_to_path_deg":2},
    {"nested":[{"official_score":12}]},
])
def test_inconsistent_or_unsupported(payload):
    with pytest.raises(ValueError):
        validate_evidence(DB(),"a","impact","measured","coach",payload)

def test_consistent_impact():
    validate_evidence(DB(),"a","impact","measured","coach",{"club_speed_mph":80,"ball_speed_mph":112,"smash_factor":1.4,"path_deg":4,"face_deg":2,"face_to_path_deg":-2})

def test_unavailable_checkpoint():
    validate_evidence(DB(),"a","checkpoint","unavailable","coach",{})


@pytest.mark.parametrize("lesson_session,accepted",[("session",True),("other",False),(None,False)])
def test_lesson_association(lesson_session,accepted):
    from app.gcie.generated_models import SessionLesson
    from app.gcie.diagnostic_validation import validate_session_lesson
    class LessonDB:
        def get(self,model,key):
            if model is Student and key=="s": return SimpleNamespace()
            if model is CoachingSession and key=="session": return SimpleNamespace(student_id="s")
            if model is SessionLesson and key=="lesson" and lesson_session: return SimpleNamespace(session_id=lesson_session)
    if accepted:
        assert validate_session_lesson(LessonDB(),"s","session","lesson").session_id=="session"
    else:
        with pytest.raises(ValueError):
            validate_session_lesson(LessonDB(),"s","session","lesson")


@pytest.mark.parametrize("kind,payload",[
 ("intake",{"handicap_index":True}),
 ("ball_flight",{"start_direction":"right"}),
 ("ball_flight",{"start_direction":"right","curvature":"banana"}),
 ("impact",{"club_speed_mph":"80"}),
 ("checkpoint",{"position":"P4","frame":1.5}),
 ("screen",{"notes":{"hidden":"claim"}}),
 ("breakout",{"pain":"false"}),
 ("intervention",{"unexpected":"value"}),
 ("outcome",{"metric":"carry","baseline":100}),
 ("impact",{}),
])
def test_strict_shape_rejects(kind,payload):
    with pytest.raises(ValueError):
        validate_evidence(DB(),"a",kind,"observed","coach",payload)

@pytest.mark.parametrize("kind,payload",[
 ("intake",{"handedness":"right","goal":"Improve contact"}),
 ("ball_flight",{"start_direction":"right","curvature":"left"}),
 ("checkpoint",{"position":"P4","frame":120,"fps":120}),
 ("intervention",{"drill":"Alignment practice"}),
 ("outcome",{"metric":"carry","unit":"yd","baseline":100,"followup":110}),
])
def test_strict_shape_accepts(kind,payload):
    validate_evidence(DB(),"a",kind,"observed","coach",payload)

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

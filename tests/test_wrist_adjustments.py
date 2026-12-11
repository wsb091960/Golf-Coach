import numpy as np
import pytest
from app.experimental_biomechanics.wrist_adjustments import articulated_wrists,WristAdjustment
from app.experimental_biomechanics.arm_adjustments import articulated_arms

@pytest.mark.parametrize("position",[f"P{i}" for i in range(1,11)])
def test_zero_wrist_adjustment(position):
    a=articulated_wrists(position)
    b=articulated_arms(position)
    for k in b:
        np.testing.assert_allclose(a[k],b[k],atol=1e-9)

@pytest.mark.parametrize("field",["lead_hinge","trail_hinge","lead_flexion","trail_flexion"])
def test_wrist_request(field):
    a=articulated_wrists("P4")
    b=articulated_wrists("P4",WristAdjustment(**{field:3}))
    assert not np.allclose(a["shaft"],b["shaft"])
    np.testing.assert_allclose(a["grip"],b["grip"])
    assert np.linalg.norm(b["clubhead"]-b["grip"])==pytest.approx(.94)
    assert np.linalg.norm(b["lead_hand"]-b["trail_hand"])==pytest.approx(.07)
    for side in ("lead","trail"):
        assert np.linalg.norm(b[side+"_shoulder"]-b[side+"_elbow"])==pytest.approx(.30)
        assert np.linalg.norm(b[side+"_elbow"]-b[side+"_hand"])==pytest.approx(.27)

def test_invalid():
    with pytest.raises(ValueError):
        articulated_wrists("P4",WristAdjustment(lead_hinge=20))

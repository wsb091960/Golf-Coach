import numpy as np
import pytest
from app.experimental_biomechanics.adjustments import Adjustment, articulated_body

@pytest.mark.parametrize("position", [f"P{i}" for i in range(1,11)])
def test_independent_body_rotations(position):
    base=articulated_body(position,Adjustment())
    pelvis=articulated_body(position,Adjustment(pelvis_turn=10))
    torso=articulated_body(position,Adjustment(torso_turn=10))
    b,p,t=[x["points"] for x in (base,pelvis,torso)]
    for key in ("hip","shoulder","lead_shoulder","trail_shoulder"):
        np.testing.assert_allclose(b[key],p[key])
    for key in ("hip","shoulder","lead_hip","trail_hip"):
        np.testing.assert_allclose(b[key],t[key])
    assert not np.allclose(b["lead_hip"],p["lead_hip"])
    assert not np.allclose(b["lead_shoulder"],t["lead_shoulder"])
    assert pelvis["rotation_separation"]==base["rotation_separation"]-10
    assert torso["rotation_separation"]==base["rotation_separation"]+10
    for points in (b,p,t):
        for a,z,length in (("hip","shoulder",.51),("lead_hip","trail_hip",.30),("lead_shoulder","trail_shoulder",.42)):
            assert np.linalg.norm(points[a]-points[z])==pytest.approx(length)

@pytest.mark.parametrize("a",[Adjustment(pelvis_turn=16),Adjustment(torso_turn=float("nan"))])
def test_reject_invalid_adjustment(a):
    with pytest.raises(ValueError):
        articulated_body("P4",a)

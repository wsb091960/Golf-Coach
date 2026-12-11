import numpy as np
import pytest
from app.experimental_biomechanics.arm_adjustments import articulated_arms
from app.experimental_biomechanics.reference import FRAMES, pose

@pytest.mark.parametrize("f",FRAMES)
def test_baseline(f):
    a=articulated_arms(f.name)
    b=pose(f)
    for key in b:
        np.testing.assert_allclose(a[key],b[key],atol=1e-9)

def test_trail_swivel():
    a=articulated_arms("P4")
    b=articulated_arms("P4",trail_swivel=10)
    assert not np.allclose(a["trail_elbow"],b["trail_elbow"])
    for key in ("lead_elbow","grip","clubhead","trail_hand"):
        np.testing.assert_allclose(a[key],b[key])
    for side in ("lead","trail"):
        assert np.linalg.norm(b[side+"_shoulder"]-b[side+"_elbow"])==pytest.approx(.30)
        assert np.linalg.norm(b[side+"_elbow"]-b[side+"_hand"])==pytest.approx(.27)

def test_invalid():
    with pytest.raises(ValueError):
        articulated_arms("P4",trail_swivel=20)

from app.experimental_biomechanics.arm_adjustments import solve_flexion_targets, arm_measurements

@pytest.mark.parametrize("lead,trail",[(30,60),(45,75),(60,45)])
def test_flexion_targets(lead,trail):
    p=solve_flexion_targets("P4",lead,trail)
    m=arm_measurements(p)
    assert m["lead_elbow_flexion"]==pytest.approx(lead)
    assert m["trail_elbow_flexion"]==pytest.approx(trail)
    assert np.linalg.norm(p["lead_hand"]-p["trail_hand"])==pytest.approx(.07)
    assert np.linalg.norm(p["clubhead"]-p["grip"])==pytest.approx(.94)
    for side in ("lead","trail"):
        assert np.linalg.norm(p[side+"_shoulder"]-p[side+"_elbow"])==pytest.approx(.30)
        assert np.linalg.norm(p[side+"_elbow"]-p[side+"_hand"])==pytest.approx(.27)

def test_invalid_flexion_target():
    with pytest.raises(ValueError):
        solve_flexion_targets("P4",-1,60)

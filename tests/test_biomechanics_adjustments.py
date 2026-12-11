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

@pytest.mark.parametrize("position", [f"P{i}" for i in range(1,11)])
@pytest.mark.parametrize("field", ["forward_bend","side_bend"])
def test_spine_adjustment(position,field):
    base=articulated_body(position,Adjustment())
    changed=articulated_body(position,Adjustment(**{field:5}))
    other="side_bend" if field=="forward_bend" else "forward_bend"
    assert changed[field]==base[field]+5
    assert changed[other]==base[other]
    for key in ("pelvis_turn","torso_turn","rotation_separation"):
        assert changed[key]==base[key]
    for key in ("hip","lead_hip","trail_hip"):
        np.testing.assert_allclose(changed["points"][key],base["points"][key])
    assert not np.allclose(changed["spine_axis"],base["spine_axis"])
    assert np.linalg.norm(changed["spine_axis"])==pytest.approx(1)
    assert np.linalg.norm(changed["points"]["shoulder"]-changed["points"]["hip"])==pytest.approx(.51)

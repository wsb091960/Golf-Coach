import numpy as np
import pytest
from app.experimental_biomechanics.adjusted_motion import AdjustedMotion, CheckpointAdjustment
from app.experimental_biomechanics.adjustments import Adjustment
from app.experimental_biomechanics.motion import sample,TIMES

def test_baseline_parity():
    m=AdjustedMotion({})
    for t in np.unique(np.r_[np.linspace(0,TIMES[-1],101),TIMES]):
        a,b=m.sample(t),sample(t)
        for k in b:
            np.testing.assert_array_equal(a[k],b[k])

def test_continuous_sway():
    m=AdjustedMotion({"P4":CheckpointAdjustment(body=Adjustment(sway_cm=1))})
    p=m.sample(TIMES[3])
    assert p["hip"][0]==pytest.approx(sample(TIMES[3])["hip"][0]+.01)
    for t in np.linspace(TIMES[2],TIMES[4],61):
        p=m.sample(t)
        assert np.linalg.norm(p["clubhead"]-p["grip"])==pytest.approx(.94)
        for side in ("lead","trail"):
            assert np.linalg.norm(p[side+"_shoulder"]-p[side+"_elbow"])==pytest.approx(.30)
            assert np.linalg.norm(p[side+"_elbow"]-p[side+"_hand"])==pytest.approx(.27)
    for t in TIMES[2:5]:
        assert np.linalg.norm(m.sample(t-1e-6)["clubhead"]-m.sample(t+1e-6)["clubhead"])<.001

def test_invalid_checkpoint():
    with pytest.raises(ValueError):
        AdjustedMotion({"P11":CheckpointAdjustment()})

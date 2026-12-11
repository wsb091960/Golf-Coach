import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.experimental_biomechanics.api import router
from app.experimental_biomechanics.motion import sample, TIMES
from app.experimental_biomechanics.reference import BALL

def test_experimental_endpoints():
    app=FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        root='/experimental/biomechanics/'
        assert client.get(root).status_code==200
        frames=client.get(root+'frames')
        assert frames.status_code==200
        assert len(frames.json()['frames'])==10
        motion=client.get(root+'motion')
        assert motion.status_code==200
        assert motion.json()['illustrative'] is True
        assert len(motion.json()['samples'])>=253

def test_integrated_geometry():
    for t in np.linspace(0,TIMES[-1],301):
        p=sample(t)
        assert all(np.isfinite(v).all() for v in p.values())
        assert np.isclose(np.linalg.norm(p['clubhead']-p['grip']),.94)
        for side in ('lead','trail'):
            assert np.isclose(np.linalg.norm(p[side+'_shoulder']-p[side+'_elbow']),.30)
            assert np.isclose(np.linalg.norm(p[side+'_elbow']-p[side+'_hand']),.27)
            assert np.isclose(np.linalg.norm(p[side+'_hip']-p[side+'_knee']),.45)
            assert np.isclose(np.linalg.norm(p[side+'_knee']-p[side+'_foot']),.44)
    assert np.allclose(sample(TIMES[6])['clubhead'],BALL,atol=1e-8)

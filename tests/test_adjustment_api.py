from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.experimental_biomechanics.api import router
import pytest

app=FastAPI()
app.include_router(router)
client=TestClient(app)
URL="/experimental/biomechanics"

@pytest.mark.parametrize("hand",["right","left"])
def test_empty_adjustment_matches_baseline(hand):
    base=client.get(URL+"/motion",params={"handedness":hand})
    result=client.post(URL+"/adjusted-motion",params={"handedness":hand},json={"changes":{}})
    assert result.status_code==200
    assert result.json()==base.json()

def test_modified_sway():
    result=client.post(URL+"/adjusted-motion",json={"changes":{"P4":{"sway_cm":1}}})
    assert result.status_code==200
    base=client.get(URL+"/motion").json()
    a=next(s for s in result.json()["samples"] if s["time"]==1)
    b=next(s for s in base["samples"] if s["time"]==1)
    assert a["points"]["hip"][0]-b["points"]["hip"][0]==pytest.approx(-.01)

@pytest.mark.parametrize("changes",[{"P11":{}},{"P4":{"unknown":1}},{"P4":{"sway_cm":100}}])
def test_rejected_adjustments(changes):
    assert client.post(URL+"/adjusted-motion",json={"changes":changes}).status_code==422

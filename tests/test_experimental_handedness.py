import numpy as np
from fastapi import FastAPI
from fastapi.testclient import TestClient
from app.experimental_biomechanics.api import router

def test_handedness():
    app=FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        for endpoint, key in [('frames','frames'),('motion','samples')]:
            url='/experimental/biomechanics/'+endpoint
            right=client.get(url).json()
            left=client.get(url+'?handedness=left').json()
            assert right['handedness']=='right'
            assert left['handedness']=='left'
            assert right['target_direction']==[-1,0,0]
            assert left['target_direction']==[1,0,0]
            for a,b in zip(right[key],left[key]):
                for k,v in a['points'].items():
                    assert np.allclose(v,np.array(b['points'][k])*[-1,1,1])
            assert client.get(url+'?handedness=invalid').status_code==422
        assert right['samples'][0]['points']['lead_foot'][0]<right['samples'][0]['points']['trail_foot'][0]

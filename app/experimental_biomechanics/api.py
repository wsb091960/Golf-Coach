from pathlib import Path
from typing import Literal
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from .reference import FRAMES, pose
from .motion import trajectory, TIMES
from functools import lru_cache

Handedness = Literal["right", "left"]

def orient_points(points, handedness):
    # Canonical geometry faces +Y with lead side +X (left-handed).
    # Reflect all points and direction vectors for right-handed anatomy.
    sign = -1 if handedness == "right" else 1
    return {k:[float(v[0])*sign,float(v[1]),float(v[2])] for k,v in points.items()}

def metadata(handedness):
    return {"handedness":handedness,"target_direction":[-1 if handedness=="right" else 1,0,0],"illustrative":True}

@lru_cache(maxsize=2)
def motion_data(handedness: Handedness = "right"):
    return {**metadata(handedness),"duration":float(TIMES[-1]),"checkpoints":TIMES.tolist(),"samples":[{"time":s["time"],"points":orient_points(s["points"],handedness)} for s in trajectory()]}

router=APIRouter(prefix='/experimental/biomechanics')
@router.get('/frames')
def frames(handedness: Handedness = "right"):
    return {**metadata(handedness),'units':'m','axes':'Y ball, Z up; target_direction defines target axis','frames':[{'name':f.name,'points':orient_points(pose(f),handedness)} for f in FRAMES]}
@router.get("/motion")
def motion(handedness: Handedness = "right"):
    return motion_data(handedness)
@router.get('/',response_class=HTMLResponse)
def viewer():
    return Path(__file__).with_name('viewer.html').read_text()

from fastapi import HTTPException
from pydantic import BaseModel
from .adjusted_motion import AdjustedMotion, CheckpointAdjustment
from .adjustments import Adjustment
from .wrist_adjustments import WristAdjustment

class AdjustmentRequest(BaseModel):
    changes: dict[str, dict[str, float]]

@router.post("/adjusted-motion")
def adjusted_motion(request: AdjustmentRequest, handedness: Handedness = "right"):
    try:
        changes={}
        for position, values in request.changes.items():
            body={k:v for k,v in values.items() if k in Adjustment.__dataclass_fields__}
            wrist={k:v for k,v in values.items() if k in WristAdjustment.__dataclass_fields__}
            arms={k:v for k,v in values.items() if k in ("elevation","lead_swivel","trail_swivel")}
            if set(values)!=set(body)|set(wrist)|set(arms):
                raise ValueError("Unknown adjustment field")
            changes[position]=CheckpointAdjustment(body=Adjustment(**body),wrist=WristAdjustment(**wrist),**arms)
        samples=AdjustedMotion(changes).trajectory()
        return {**metadata(handedness),"duration":float(TIMES[-1]),"checkpoints":TIMES.tolist(),
                "samples":[{"time":s["time"],"points":orient_points(s["points"],handedness)} for s in samples]}
    except (ValueError,TypeError) as exc:
        raise HTTPException(status_code=422,detail=str(exc)) from exc

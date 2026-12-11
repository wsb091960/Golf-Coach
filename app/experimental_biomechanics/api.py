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

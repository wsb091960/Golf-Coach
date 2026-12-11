from pathlib import Path
from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from .reference import FRAMES, pose
from .motion import trajectory, TIMES
from functools import lru_cache
@lru_cache(maxsize=1)
def motion_data():
    return {"illustrative":True,"duration":float(TIMES[-1]),"checkpoints":TIMES.tolist(),"samples":trajectory()}
router=APIRouter(prefix='/experimental/biomechanics')
@router.get('/frames')
def frames():
    return {'units':'m','axes':'+X target, +Y ball, +Z up','illustrative':True,'frames':[{'name':f.name,'points':{k:v.tolist() for k,v in pose(f).items()}} for f in FRAMES]}
@router.get("/motion")
def motion():
    return motion_data()
@router.get('/',response_class=HTMLResponse)
def viewer():
    return Path(__file__).with_name('viewer.html').read_text()

"""Illustrative timed motion; re-solve joints at each sample."""
import numpy as np
from scipy.spatial.transform import Rotation, RotationSpline
from scipy.interpolate import PchipInterpolator
from .biomechanics import orientation, interpolate, unit, body_frame
from .reference import FRAMES, Keyframe, pose, TRAIL_LIFT
TIMES=np.array([0,.35,.7,1.0,1.10,1.19,1.25,1.39,1.65,2.1])
FIELDS=('turn','pelvis','bend','side','shift')
curve=PchipInterpolator(TIMES,[[getattr(f,k) for k in FIELDS]+list(f.grip) for f in FRAMES])
# Construct shaft frames with a continuous minimal-rotation transport.
rots=[Rotation.align_vectors([unit(FRAMES[0].shaft)],[[0,0,1]])[0]]
for f in FRAMES[1:]:
    prev=rots[-1].apply([0,0,1]); nxt=unit(f.shaft)
    rots.append(Rotation.align_vectors([nxt],[prev])[0]*rots[-1])
shaft_curve=RotationSpline(TIMES,Rotation.from_quat([r.as_quat() for r in rots]))
lift_curve=PchipInterpolator(TIMES,[TRAIL_LIFT[f.name] for f in FRAMES])
body_curves=[RotationSpline(TIMES,Rotation.from_quat([r.as_quat() for r in rs])) for rs in ([orientation(f.turn,f.bend,f.side) for f in FRAMES],[orientation(f.pelvis) for f in FRAMES],[orientation(0,f.bend,f.side) for f in FRAMES])]
def sample(t):
    if not np.isfinite(t) or not 0<=t<=TIMES[-1]: raise ValueError('Invalid time')
    v=curve(t); shaft=shaft_curve(t).apply([0,0,1])
    rotations=tuple(c(t) for c in body_curves)
    b=body_frame([v[4],0,.87],*v[[0,2,3,1]],rotations=rotations)
    grip=b['shoulder']+v[5:]
    # Project shared grip into both reachable arm spheres, preserving hand spacing.
    for _ in range(30):
        for side,sign in [('lead',1),('trail',-1)]:
            center=b[side+'_shoulder']-sign*.035*shaft
            delta=grip-center; d=np.linalg.norm(delta)
            if d>.5699: grip=center+delta*.5699/d
    return pose(Keyframe('sample',*v[:5],tuple(grip-b['shoulder']),tuple(shaft)),trail_lift=float(lift_curve(t)),rotations=rotations)
def trajectory():
    ts=np.unique(np.r_[np.linspace(0,TIMES[-1],253),TIMES]); return [{'time':float(t),'points':{k:v.tolist() for k,v in sample(t).items()}} for t in ts]

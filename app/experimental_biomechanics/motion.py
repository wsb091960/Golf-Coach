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
# Shape-preserving angular interpolation on the backswing. Unwrap azimuth
# to avoid quaternion transport overshoot; elevation stays within keyframe bounds.
back_dirs=np.array([unit(f.shaft) for f in FRAMES[:4]])
back_az=np.unwrap(np.arctan2(back_dirs[:,1],back_dirs[:,0]))
back_el=np.arctan2(back_dirs[:,2],np.linalg.norm(back_dirs[:,:2],axis=1))
back_angles=PchipInterpolator(TIMES[:4],np.column_stack((back_az,back_el)))
# Use a short great-circle arc near the top rather than rotating azimuth
# around the near-vertical P3 shaft. Ease to zero shaft angular velocity at P4
# on both sides, keeping the accepted P1-P3 segment and P7 contact.
from scipy.spatial.transform import Slerp
top_times=TIMES[2:5]
top_arc=Slerp(top_times,Rotation.from_quat([r.as_quat() for r in rots[2:5]]))
def shaft_at(t):
    if t<TIMES[2]:
        az,el=back_angles(t)
        return np.array([np.cos(el)*np.cos(az),np.cos(el)*np.sin(az),np.sin(el)])
    if t<=TIMES[4]:
        i=2 if t<=TIMES[3] else 3
        lo,hi=TIMES[i:i+2]
        u=(t-lo)/(hi-lo)
        eased=(u+u*u-u*u*u) if i==2 else (2*u*u-u*u*u)
        return top_arc(lo+(hi-lo)*eased).apply([0,0,1])
    return shaft_curve(t).apply([0,0,1])
def sample(t):
    if not np.isfinite(t) or not 0<=t<=TIMES[-1]: raise ValueError('Invalid time')
    v=curve(t); shaft=shaft_at(t)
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

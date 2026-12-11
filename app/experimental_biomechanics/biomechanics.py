"""Experimental right-handed geometry, metres; +X target, +Y ball, +Z up."""
import numpy as np
from scipy.spatial.transform import Rotation, Slerp

def vec(x):
    a=np.asarray(x,dtype=float)
    if a.shape!=(3,) or not np.isfinite(a).all(): raise ValueError('Expected finite 3-vector')
    return a

def unit(x):
    a=vec(x); n=np.linalg.norm(a)
    if n<1e-10: raise ValueError('Degenerate direction')
    return a/n

def orientation(turn=0,bend=0,side=0):
    if not np.isfinite([turn,bend,side]).all(): raise ValueError('Nonfinite angles')
    return Rotation.from_euler('y',-side,degrees=True)*Rotation.from_euler('x',-bend,degrees=True)*Rotation.from_euler('z',-turn,degrees=True)

def interpolate(a,b,t):
    if not 0<=t<=1: raise ValueError('Fraction outside [0,1]')
    return Slerp([0,1],Rotation.from_quat([a.as_quat(),b.as_quat()]))([t])[0]

def solve_joint(origin,end,pole,upper,lower):
    """Analytic two-link IK. Reject unreachable targets rather than silently stretching."""
    a,b=vec(origin),vec(end); pole=vec(pole)
    if not np.isfinite([upper,lower]).all() or min(upper,lower)<=0: raise ValueError('Invalid lengths')
    d=np.linalg.norm(b-a)
    if d<1e-10 or d>upper+lower+1e-10 or d<abs(upper-lower)-1e-10: raise ValueError('Unreachable target')
    u=unit(b-a); along=(upper**2-lower**2+d*d)/(2*d); h=np.sqrt(max(0,upper**2-along**2))
    if h<1e-10: return a+along*u
    v=unit(pole-u*np.dot(pole,u))
    return a+along*u+h*v

def body_frame(hip,turn,bend,side,pelvis_turn,trunk_length=.51,shoulder_width=.42,hip_width=.30, rotations=None):
    hip=vec(hip)
    if not np.isfinite([trunk_length,shoulder_width,hip_width]).all() or min(trunk_length,shoulder_width,hip_width)<=0: raise ValueError('Invalid dimensions')
    torso=orientation(turn,bend,side); pelvis=orientation(pelvis_turn); trunk=orientation(0,bend,side)
    if rotations is not None: torso,pelvis,trunk=rotations
    shoulder=hip+trunk.apply([0,0,trunk_length]); s=torso.apply([shoulder_width/2,0,0]); p=pelvis.apply([hip_width/2,0,0])
    return dict(hip=hip,shoulder=shoulder,lead_shoulder=shoulder+s,trail_shoulder=shoulder-s,lead_hip=hip+p,trail_hip=hip-p)

def club_head(grip,direction,length=.94):
    if not np.isfinite(length) or length<=0: raise ValueError('Invalid club length')
    return vec(grip)+unit(direction)*length

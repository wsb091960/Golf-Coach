"""Geometric arm articulation with shared grip; not anatomical humeral rotation."""
import numpy as np
from scipy.spatial.transform import Rotation
from .biomechanics import solve_joint, unit
from .reference import pose
from .adjustments import adjusted_frames, Adjustment

def articulated_arms(position, adjustment=Adjustment(), elevation=0., lead_swivel=0., trail_swivel=0.):
    values=np.array([elevation,lead_swivel,trail_swivel],dtype=float)
    if not np.isfinite(values).all() or np.any(np.abs(values)>15):
        raise ValueError("Arm adjustment outside experimental bounds")
    f=next(f for f in adjusted_frames(position,adjustment) if f.name==position)
    p=pose(f)
    grip=p["shoulder"]+Rotation.from_euler("x",elevation,degrees=True).apply(p["grip"]-p["shoulder"])
    shaft=p["shaft"]
    result=dict(p)
    result.update(grip=grip,clubhead=grip+.94*shaft)
    for side,sign,swivel in (("lead",1,lead_swivel),("trail",-1,trail_swivel)):
        shoulder=p[side+"_shoulder"]
        hand=grip+sign*.035*shaft
        axis=unit(hand-shoulder)
        pole=Rotation.from_rotvec(axis*np.radians(swivel)).apply([sign*.6,-.4,-.8])
        elbow=solve_joint(shoulder,hand,pole,.30,.27)
        result.update({side+"_hand":hand,side+"_elbow":elbow,side+"_wrist":hand-.06*unit(hand-elbow)})
    return result

def arm_measurements(points):
    """Elbow flexion in degrees, zero at full extension."""
    result={}
    for side in ("lead","trail"):
        elbow=points[side+"_elbow"]
        upper=unit(points[side+"_shoulder"]-elbow)
        lower=unit(points[side+"_hand"]-elbow)
        result[side+"_elbow_flexion"]=float(180-np.degrees(np.arccos(np.clip(np.dot(upper,lower),-1,1))))
    return result

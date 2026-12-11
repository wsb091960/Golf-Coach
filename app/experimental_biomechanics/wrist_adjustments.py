"""Experimental wrist-driven shaft adjustments, not anatomical wrist angles."""
from dataclasses import dataclass
import numpy as np
from scipy.spatial.transform import Rotation
from .biomechanics import unit, solve_joint
from .arm_adjustments import articulated_arms
from .adjustments import Adjustment

@dataclass(frozen=True)
class WristAdjustment:
    lead_hinge: float = 0.
    trail_hinge: float = 0.
    lead_flexion: float = 0.
    trail_flexion: float = 0.

def articulated_wrists(position, wrist=WristAdjustment(), body=Adjustment()):
    values=np.array([wrist.lead_hinge,wrist.trail_hinge,wrist.lead_flexion,wrist.trail_flexion],dtype=float)
    if not np.isfinite(values).all() or np.any(np.abs(values)>15):
        raise ValueError("Wrist request outside experimental bounds")
    p=articulated_arms(position,body)
    shaft=p["shaft"]
    # Each request contributes in a forearm-relative frame. The rigid shared
    # club permits one resulting shaft direction, not four independent angles.
    delta=np.zeros(3)
    for side,hinge,flex in (("lead",values[0],values[2]),("trail",values[1],values[3])):
        forearm=unit(p[side+"_hand"]-p[side+"_elbow"])
        normal=np.cross(forearm,shaft)
        if np.linalg.norm(normal)<1e-8:
            if hinge or flex: raise ValueError("Degenerate wrist reference frame")
            continue
        normal=unit(normal)
        transverse=unit(np.cross(normal,forearm))
        delta+=np.radians(hinge)*normal+np.radians(flex)*transverse
    shaft=Rotation.from_rotvec(delta/2).apply(shaft)
    grip=p["grip"]
    result=dict(p,shaft=shaft,clubhead=grip+.94*shaft)
    for side,sign in (("lead",1),("trail",-1)):
        hand=grip+sign*.035*shaft
        shoulder=p[side+"_shoulder"]
        elbow=solve_joint(shoulder,hand,[sign*.6,-.4,-.8],.30,.27)
        result.update({side+"_hand":hand,side+"_elbow":elbow,side+"_wrist":hand-.06*unit(hand-elbow)})
    return result

"""Experimental geometric adjustments, not measured joint kinematics."""
from dataclasses import dataclass, replace
import math
import numpy as np
from scipy.spatial.transform import Rotation
from .reference import FRAMES

@dataclass(frozen=True)
class Adjustment:
    pelvis_turn: float = 0
    torso_turn: float = 0
    forward_bend: float = 0
    side_bend: float = 0
    sway_cm: float = 0
    grip_height_cm: float = 0
    grip_depth_cm: float = 0
    shaft_pitch: float = 0

LIMITS = dict(pelvis_turn=15, torso_turn=15, forward_bend=10,
              side_bend=10, sway_cm=4, grip_height_cm=5,
              grip_depth_cm=5, shaft_pitch=15)

def adjusted_frames(position: str, adjustment: Adjustment):
    if position not in {f.name for f in FRAMES}:
        raise ValueError("Unknown swing position")
    for name, limit in LIMITS.items():
        value = getattr(adjustment, name)
        if not math.isfinite(value) or abs(value)>limit:
            raise ValueError(f"{name} outside experimental bounds")
    result=[]
    for f in FRAMES:
        if f.name != position:
            result.append(f)
            continue
        grip=np.array(f.grip)+[0, adjustment.grip_depth_cm/100, adjustment.grip_height_cm/100]
        shaft=Rotation.from_euler("x", adjustment.shaft_pitch, degrees=True).apply(f.shaft)
        result.append(replace(f, pelvis=f.pelvis+adjustment.pelvis_turn,
            turn=f.turn+adjustment.torso_turn, bend=f.bend+adjustment.forward_bend,
            side=f.side+adjustment.side_bend, shift=f.shift+adjustment.sway_cm/100,
            grip=tuple(grip), shaft=tuple(shaft)))
    return tuple(result)

def articulated_body(position: str, adjustment: Adjustment):
    """Independent absolute torso/pelvis rotations in canonical coordinates.
    Return geometry only; full limb IK and continuous motion are separate gates.
    """
    from .biomechanics import body_frame
    f=next(f for f in adjusted_frames(position, adjustment) if f.name==position)
    points=body_frame([f.shift,0,.87],f.turn,f.bend,f.side,f.pelvis)
    spine=points["shoulder"]-points["hip"]
    axis=spine/np.linalg.norm(spine)
    return {"position":position,"torso_turn":f.turn,"pelvis_turn":f.pelvis,
            "forward_bend":f.bend,"side_bend":f.side,
            "spine_axis":axis.tolist(),
            "spine_inclination":float(np.degrees(np.arccos(np.clip(axis[2],-1,1)))),
            "rotation_separation":f.turn-f.pelvis,"points":points}

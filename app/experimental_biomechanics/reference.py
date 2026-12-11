"""Illustrative right-handed keyframes, not measured human motion."""
from dataclasses import dataclass
import numpy as np
from .biomechanics import body_frame, solve_joint, club_head, unit, orientation
@dataclass(frozen=True)
class Keyframe:
    name:str
    turn:float
    pelvis:float
    bend:float
    side:float
    shift:float
    grip:tuple
    shaft:tuple
# Grip offset in world coordinates relative to shoulder center; shaft points toward head.
FRAMES=(
Keyframe('P1',0,0,30,5,0,(0,.20,-.43),(0,.35,-.938)),
Keyframe('P2',-35,-15,30,0,-.02,(-.30,.22,-.25),(-1,0,0)),
Keyframe('P3',-65,-30,28,-8,-.03,(-.35,.16,.10),(-.25,.1,.96)),
Keyframe('P4',-90,-45,25,-12,-.03,(-.28,-.12,.28),(.9,.3,.1)),
Keyframe('P5',-35,5,30,8,.02,(-.23,.18,.08),(-.5,.2,.84)),
Keyframe('P6',10,30,30,18,.04,(-.16,.20,-.22),(-1,0,0)),
Keyframe('P7',25,40,30,18,.05,(.12,.16,-.36),(-.14,.35,-.93)),
Keyframe('P8',55,65,25,15,.06,(.33,.20,-.20),(1,0,0)),
Keyframe('P9',90,80,15,5,.06,(.28,.12,.20),(.2,0,.98)),
Keyframe('P10',105,90,5,0,.06,(.12,-.15,.32),(-.8,-.2,-.4)))
def angle(a,b,c):
    return float(np.degrees(np.arccos(np.clip(np.dot(unit(a-b),unit(c-b)),-1,1))))
def pose(frame, trail_lift=None, rotations=None, release=None):
    f=frame; trail_lift=TRAIL_LIFT.get(f.name,0) if trail_lift is None else trail_lift; b=body_frame([f.shift,0,.87],f.turn,f.bend,f.side,f.pelvis,rotations=rotations)
    grip=b['shoulder']+np.array(f.grip); shaft=unit(f.shaft)
    b.update(grip=grip,clubhead=club_head(grip,shaft),shaft=shaft)
    for side,sign in [('lead',1),('trail',-1)]:
        hand=grip+sign*.035*shaft
        shoulder=b[side+'_shoulder']; hip=b[side+'_hip']; foot=np.array([sign*.19,0,.035+(trail_lift if sign<0 else 0)])
        elbow=solve_joint(shoulder,hand,[sign*.6,-.4,-.8],.30,.27)
        toe=np.array([sign*.19,.14,.015])
        r=0 if sign>0 else trail_lift/.10
        from scipy.spatial.transform import Rotation
        rot=orientation(35*r)*Rotation.from_euler('x',-35*r,degrees=True)
        foot=toe+rot.apply([0,-.14,.020])
        heel=toe+rot.apply([0,-.22,0])
        knee=solve_joint(hip,foot,[0,1,0],.45,.44)
        b.update({side+'_toe':toe,side+'_heel':heel,side+'_wrist':hand-.06*unit(hand-elbow)})
        b.update({side+'_hand':hand,side+'_elbow':elbow,side+'_foot':foot,side+'_knee':knee})
        for a,j,c in [(shoulder,elbow,hand),(hip,knee,foot)]:
            if not 20<=angle(a,j,c)<=180: raise ValueError('Illustrative flexion bound exceeded')
    return b

# Fixed contact target: address clubhead point, not a modeled ball surface.
from dataclasses import replace
TRAIL_LIFT={f'P{i}':h for i,h in enumerate([0,0,0,0,0,.005,.025,.065,.09,.10],1)}
BALL=pose(FRAMES[0])['clubhead']
f=replace(FRAMES[6],bend=40); p=pose(f); direction=unit([-.10,.25,-.96]); grip=BALL-.94*direction
FRAMES=FRAMES[:6]+(replace(f,grip=tuple(grip-p['shoulder']),shaft=tuple(direction)),)+FRAMES[7:]

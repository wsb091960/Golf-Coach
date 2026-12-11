"""Kinematic diagnostics, not measured joint angles or dynamics."""
import numpy as np
from .motion import sample, TIMES, body_curves, shaft_curve
from .reference import angle
from .biomechanics import unit

def diagnostics(hz=240):
    if not isinstance(hz,int) or not 60<=hz<=1000: raise ValueError('sample rate outside range')
    t=np.linspace(0,TIMES[-1],round(TIMES[-1]*hz)+1)
    poses=[sample(x) for x in t]
    head=np.array([p['clubhead'] for p in poses]); vel=np.gradient(head,t,axis=0,edge_order=2); acc=np.gradient(vel,t,axis=0,edge_order=2)
    arm=np.array([unit(p["lead_hand"]-p["lead_shoulder"]) for p in poses]); arm_rate=np.linalg.norm(np.gradient(arm,t,axis=0,edge_order=2),axis=1)
    return dict(arm_rate=arm_rate,time=t,club_speed=np.linalg.norm(vel,axis=1),club_acceleration=np.linalg.norm(acc,axis=1),torso_rate=np.linalg.norm(body_curves[0](t,1),axis=1),pelvis_rate=np.linalg.norm(body_curves[1](t,1),axis=1),shaft_rate=np.linalg.norm(shaft_curve(t,1),axis=1),lead_wrist_proxy=np.array([angle(p['lead_elbow'],p['lead_hand'],p['lead_hand']+p['shaft']) for p in poses]),trail_wrist_proxy=np.array([angle(p['trail_elbow'],p['trail_hand'],p['trail_hand']+p['shaft']) for p in poses]))

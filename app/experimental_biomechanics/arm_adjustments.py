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

def solve_flexion_targets(position, lead_flexion, trail_flexion,
                          adjustment=Adjustment(), lead_swivel=0., trail_swivel=0.):
    """Solve shared grip nearest baseline on intersection of reach spheres.
    Swivel controls elbow plane, not measured humeral axial rotation.
    """
    angles=np.array([lead_flexion,trail_flexion],dtype=float)
    swivels=np.array([lead_swivel,trail_swivel],dtype=float)
    if not np.isfinite(angles).all() or np.any(angles<1) or np.any(angles>150):
        raise ValueError("Flexion outside experimental bounds")
    if not np.isfinite(swivels).all() or np.any(np.abs(swivels)>15):
        raise ValueError("Swivel outside experimental bounds")
    p=articulated_arms(position,adjustment)
    shaft=p["shaft"]
    centers=[p["lead_shoulder"]-.035*shaft,p["trail_shoulder"]+.035*shaft]
    radii=np.sqrt(.30**2+.27**2+2*.30*.27*np.cos(np.radians(angles)))
    c1,c2=centers
    d=np.linalg.norm(c2-c1)
    if d<1e-9 or d>sum(radii) or d<abs(radii[0]-radii[1]):
        raise ValueError("Incompatible elbow targets for shared grip")
    axis=(c2-c1)/d
    x=(radii[0]**2-radii[1]**2+d*d)/(2*d)
    center=c1+x*axis
    radius=np.sqrt(max(0,radii[0]**2-x*x))
    delta=p["grip"]-center
    radial=delta-axis*np.dot(delta,axis)
    if np.linalg.norm(radial)<1e-9:
        raise ValueError("Ambiguous grip solution")
    grip=center+radius*unit(radial)
    result=dict(p,grip=grip,clubhead=grip+.94*shaft)
    for side,sign,swivel in (("lead",1,lead_swivel),("trail",-1,trail_swivel)):
        shoulder=p[side+"_shoulder"]
        hand=grip+sign*.035*shaft
        pole=Rotation.from_rotvec(unit(hand-shoulder)*np.radians(swivel)).apply([sign*.6,-.4,-.8])
        elbow=solve_joint(shoulder,hand,pole,.30,.27)
        result.update({side+"_hand":hand,side+"_elbow":elbow,side+"_wrist":hand-.06*unit(hand-elbow)})
    return result

def shoulder_measurements(points):
    """Torso-relative geometric angles; axial humeral twist is unobservable
    from joint centers alone. Elbow plane is reported as a proxy only."""
    x=unit(points["lead_shoulder"]-points["trail_shoulder"])
    trunk=unit(points["shoulder"]-points["hip"])
    z=unit(trunk-x*np.dot(trunk,x))
    y=unit(np.cross(z,x))
    result={}
    for side,sign in (("lead",1),("trail",-1)):
        upper=unit(points[side+"_elbow"]-points[side+"_shoulder"])
        lower=unit(points[side+"_hand"]-points[side+"_elbow"])
        result[side+"_shoulder_elevation"]=float(np.degrees(np.arccos(np.clip(-np.dot(upper,z),-1,1))))
        result[side+"_shoulder_horizontal_angle"]=float(np.degrees(np.arctan2(np.dot(upper,y),sign*np.dot(upper,x))))
        ref=z-upper*np.dot(z,upper)
        plane=lower-upper*np.dot(lower,upper)
        result[side+"_elbow_plane_proxy"]=None
        if min(np.linalg.norm(ref),np.linalg.norm(plane))>1e-8:
            ref,plane=unit(ref),unit(plane)
            result[side+"_elbow_plane_proxy"]=float(np.degrees(np.arctan2(np.dot(upper,np.cross(ref,plane)),np.dot(ref,plane))))
        result[side+"_anatomical_axial_rotation"]=None
    return result

"""Continuous geometric modifications of the accepted baseline motion."""
from dataclasses import dataclass, field
import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.spatial.transform import Rotation
from .motion import TIMES, sample
from .reference import FRAMES, Keyframe, pose, TRAIL_LIFT
from .biomechanics import unit, solve_joint, body_frame
from .adjustments import Adjustment, adjusted_frames
from .wrist_adjustments import WristAdjustment, articulated_wrists
from .arm_adjustments import articulated_arms, solve_flexion_targets

@dataclass(frozen=True)
class CheckpointAdjustment:
    body: Adjustment = field(default_factory=Adjustment)
    wrist: WristAdjustment = field(default_factory=WristAdjustment)
    elevation: float = 0.
    lead_swivel: float = 0.
    trail_swivel: float = 0.
    flexion: tuple | None = None

class AdjustedMotion:
    def __init__(self, changes):
        if set(changes)-{f.name for f in FRAMES}:
            raise ValueError("Unknown checkpoint")
        self.changes=dict(changes)
        offsets=[]
        for f,t in zip(FRAMES,TIMES):
            a=changes.get(f.name,CheckpointAdjustment())
            base=sample(t)
            if a==CheckpointAdjustment():
                offsets.append(np.zeros(13))
                continue
            modified=next(x for x in adjusted_frames(f.name,a.body) if x.name==f.name)
            w=articulated_wrists(f.name,a.wrist,a.body)
            # Combine wrist-derived shaft with arm targets using the shared grip.
            arm=articulated_arms(f.name,a.body,a.elevation,a.lead_swivel,a.trail_swivel)
            if a.flexion is not None:
                if a.elevation or a.wrist!=WristAdjustment():
                    raise ValueError("Combined flexion targets and wrist/elevation requests not yet supported")
                arm=solve_flexion_targets(f.name,*a.flexion,a.body,a.lead_swivel,a.trail_swivel)
            rotation=Rotation.align_vectors([w["shaft"]],[base["shaft"]])[0].as_rotvec()
            body_delta=[modified.turn-f.turn,modified.pelvis-f.pelvis,modified.bend-f.bend,modified.side-f.side,modified.shift-f.shift]
            offsets.append(np.r_[body_delta,arm["grip"]-base["grip"],rotation,a.lead_swivel,a.trail_swivel])
        self.offset=PchipInterpolator(TIMES,offsets)
    def sample(self,t):
        from .motion import curve,body_curves,lift_curve
        base=sample(t)
        d=self.offset(t)
        if not np.any(d):
            return base
        v=curve(t)
        shaft=Rotation.from_rotvec(d[8:11]).apply(base["shaft"])
        angles=v[:5]+d[:5]
        # Compose incremental rotations with baseline orientation to avoid
        # replacing the accepted body interpolation at zero adjustment.
        from .biomechanics import orientation
        old=[orientation(v[0],v[2],v[3]),orientation(v[1]),orientation(0,v[2],v[3])]
        new=[orientation(angles[0],angles[2],angles[3]),orientation(angles[1]),orientation(0,angles[2],angles[3])]
        rotations=tuple(n*o.inv()*c(t) for n,o,c in zip(new,old,body_curves))
        b=body_frame([angles[4],0,.87],*angles[[0,2,3,1]],rotations=rotations)
        grip=base["grip"]+d[5:8]
        p=pose(Keyframe("sample",*angles,tuple(grip-b["shoulder"]),tuple(shaft)),trail_lift=float(lift_curve(t)),rotations=rotations)
        for side,sign,swivel in (("lead",1,d[11]),("trail",-1,d[12])):
            hand=p[side+"_hand"]
            shoulder=p[side+"_shoulder"]
            pole=Rotation.from_rotvec(unit(hand-shoulder)*np.radians(swivel)).apply([sign*.6,-.4,-.8])
            elbow=solve_joint(shoulder,hand,pole,.30,.27)
            p.update({side+"_elbow":elbow,side+"_wrist":hand-.06*unit(hand-elbow)})
        return p
    def trajectory(self):
        times=np.unique(np.r_[np.linspace(0,TIMES[-1],253),TIMES])
        return [{"time":float(t),"points":{k:v.tolist() for k,v in self.sample(t).items()}} for t in times]

"""Numerical acceptance diagnostics; never infer measured anatomy from presets."""
import numpy as np
from .anatomy import diagnostics
from .motion import sample, TIMES
from .reference import BALL

def convergence(rates=(120,240,480,960), tolerance=.05):
    rows=[]
    for hz in rates:
        d=diagnostics(hz)
        mask=(d['time']>=TIMES[3]) & (d['time']<=TIMES[6])
        rows.append(dict(hz=hz, speed=float(max(d['club_speed'][mask])), acceleration=float(max(d['club_acceleration'][mask]))))
    a,b=rows[-2:]; delta=abs(b['acceleration']-a['acceleration'])/b['acceleration']
    return dict(rows=rows, relative_acceleration_change=delta, converged=bool(delta<=tolerance), tolerance=tolerance)

def contact_error():
    return float(np.linalg.norm(sample(TIMES[6])['clubhead']-BALL))

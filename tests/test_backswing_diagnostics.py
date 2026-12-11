import numpy as np
from app.experimental_biomechanics.motion import sample, TIMES

def test_backswing_diagnostics():
    times=np.linspace(TIMES[0],TIMES[3],401)
    poses=[sample(t) for t in times]
    for key in ('clubhead','grip'):
        p=np.array([s[key] for s in poses])
        d=np.diff(p,axis=0)
        lengths=np.linalg.norm(d,axis=1)
        cos=np.sum(d[:-1]*d[1:],axis=1)/np.maximum(lengths[:-1]*lengths[1:],1e-12)
        angles=np.degrees(np.arccos(np.clip(cos,-1,1)))
        # Compare nonadjacent samples to identify potential path returns.
        dist=np.linalg.norm(p[:,None]-p[None,:],axis=2)
        mask=np.abs(times[:,None]-times[None,:])>.15
        nearest=np.min(dist[mask])
        print(f'{key}: length={lengths.sum():.4f} m; max local turn={angles.max():.2f} deg; nearest separated points={nearest:.4f} m; vertical reversals={np.count_nonzero(np.diff(np.sign(d[:,2])))}',flush=True)
        assert np.isfinite(p).all()
    assert np.allclose([np.linalg.norm(s['clubhead']-s['grip']) for s in poses],.94,atol=1e-6)

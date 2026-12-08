"""Exact published D.10 CEM point estimate and influence function."""
import numpy as np
def require(ok,message):
    if not ok: raise RuntimeError(message)

def cem_scores(d,y,cells):
    """ATT in overlapping CEM strata, with estimated-control-mean influence."""
    _,g=np.unique(cells,return_inverse=True);ng=int(g.max())+1
    n1=np.bincount(g,weights=d,minlength=ng);n0=np.bincount(g,weights=1-d,minlength=ng)
    keep=(n1[g]>0)&(n0[g]>0);N1=float(d[keep].sum())
    require(N1>0,'No CEM overlap')
    total0=np.bincount(g,weights=(1-d)*y,minlength=ng)
    mu0=np.divide(total0,n0,out=np.zeros(ng),where=n0>0)
    ratio=np.divide(n1,n0,out=np.zeros(ng),where=n0>0)
    beta=float(np.sum(d[keep]*(y[keep]-mu0[g[keep]]))/N1)
    influence=np.where(keep,(d*(y-mu0[g]-beta)+(1-d)*ratio[g]*(mu0[g]-y))/N1,0.)
    return beta,influence,dict(overlap_rows=int(keep.sum()),treated_total=int(d.sum()),treated_overlap=int(N1),
        overlap_cells=int(((n1>0)&(n0>0)).sum()),control_weight_max=float(ratio[(n1>0)&(n0>0)].max()))

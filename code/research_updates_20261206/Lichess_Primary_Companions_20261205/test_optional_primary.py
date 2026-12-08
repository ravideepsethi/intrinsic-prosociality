"""Finite-weight numerical checks of generated-rule uncertainty."""
from pathlib import Path
import sys
import unittest
import tempfile
from types import SimpleNamespace
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'runtime/code'))
import optional_primary as o


def residualize(a,x,w):
    return a-x@np.linalg.solve(x.T@(w[:,None]*x),x.T@(w[:,None]*a))


class GeneratedRuleTests(unittest.TestCase):
    def test_case_weight_derivative_includes_training_rule(self):
        rng=np.random.default_rng(504121)
        n=421
        x=np.column_stack([np.ones(n),rng.normal(size=(n,3))])
        t=rng.normal(size=(n,8))+x[:,1,None]*np.arange(1,9)[None,:]/4
        z=t@np.arange(1,9)/12+rng.normal(size=n)+x[:,2]
        y=t@np.linspace(-.2,.4,8)+rng.normal(size=n)+x[:,1]*2
        raw=np.column_stack([z,t,y]);w=np.ones(n)
        rr=residualize(raw,x,w);zr=rr[:,0];tr=rr[:,1:9];yr=rr[:,-1]
        fit=o.calibration_coefficients(zr,tr,yr)
        generated,fixed,direct=o.calibration_influence(zr,tr,yr,fit)
        self.assertGreater(float(np.linalg.norm(generated-fixed)),1e-3)
        def refit(weights):
            r=residualize(raw,x,weights);zz=r[:,0];tt=r[:,1:9];yy=r[:,-1]
            beta=np.linalg.solve(tt.T@(weights[:,None]*tt),tt.T@(weights*yy))
            den=float(zz@(weights*zz))
            return float(zz@(weights*(tt@beta)))/den,float(zz@(weights*yy))/den
        for i in (0,49,177,420):
            eps=1e-4;wp=w.copy();wm=w.copy();wp[i]+=eps;wm[i]-=eps
            plus=refit(wp);minus=refit(wm)
            self.assertAlmostEqual((plus[0]-minus[0])/(2*eps),generated[i],places=9)
            self.assertAlmostEqual((plus[1]-minus[1])/(2*eps),direct[i],places=9)
            numerical_ratio=(plus[0]/plus[1]-minus[0]/minus[1])/(2*eps)
            expected=generated[i]/fit['direct']-fit['coefficient']*direct[i]/fit['direct']**2
            self.assertAlmostEqual(numerical_ratio,expected,places=9)

    def test_full_controls_would_make_the_calibration_tautological(self):
        rng=np.random.default_rng(41);n=302
        x=np.column_stack([np.ones(n),rng.normal(size=(n,3))])
        t=rng.normal(size=(n,8));z=rng.normal(size=n)+t[:,0];y=rng.normal(size=n)+t[:,1]
        train=residualize(np.column_stack([t,y]),x,np.ones(n))
        beta=np.linalg.lstsq(train[:,:8],train[:,-1],rcond=None)[0]
        outer=np.column_stack([x,t]);res=residualize(np.column_stack([z,t@beta]),outer,np.ones(n))
        self.assertLess(abs(float(res[:,0]@res[:,1])),1e-10)

    def test_complier_calibration_donor_end_to_end(self):
        rng=np.random.default_rng(8125);n=2400
        ids=np.arange(n,dtype=np.int64)
        z=rng.normal(0,.04,n);d=rng.binomial(1,1/(1+np.exp(-12*z)))
        fair=rng.poisson(3,n);kind=rng.binomial(fair,.25)
        q=dict(row_id=ids,uniform_keep=np.ones(n,bool),recipient_id=ids,
               opponent_id=ids+n,received=d,y=rng.binomial(1,.12+.04*d),
               reached=rng.binomial(1,.7,n),recipient_rating=rng.uniform(1300,1700,n),
               opponent_rating=rng.uniform(1300,1700,n),month_code=np.zeros(n,np.int64),
               tc_base_s=np.full(n,60),tc_inc_s=np.zeros(n,np.int64),
               archive_start_ms=1706745600000+rng.integers(0,28*24,n)*3600000,
               fair_90=fair,kind_90=kind,disconnect_90=rng.poisson(4,n),
               receipt_90=rng.poisson(2,n),claim_90=rng.poisson(5,n),
               pre_games_90d=rng.poisson(120,n),environment_supported=np.ones(n,bool),
               log_opponent_games90=rng.normal(4,1,n),
               opponent_observed_disconnect_rate=rng.uniform(0,.1,n),
               opponent_observed_chooser_rate=rng.uniform(0,.1,n),
               speed=np.full(n,'bullet'))
        scores=dict(row_id=ids,n_A=np.full(n,20),n_B=np.full(n,8),n_C=np.full(n,12),
                    counterparts_A=rng.integers(5,18,n),expected_A=rng.uniform(0,.05,n),adjusted_A=z)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);(root/'report').mkdir();src=root/'q.parquet';sc=root/'s.parquet'
            pq.write_table(pa.table(q),src);pq.write_table(pa.table(scores),sc)
            args=SimpleNamespace(memory_gb=8,workers=2)
            o.complier_traits(args,root,'synthetic_optional',src,sc)
            o.calibration(args,root,'synthetic_optional',src,sc)
            o.donor_summary(args,root,'synthetic_optional',src,sc)
            r=o.b.read(root/'report/ITEM09_COMPLIERS.json')
            self.assertEqual(len(r['rows']),11)
            self.assertEqual(r['rows'][0]['n'],n)
            self.assertEqual(next(x for x in r['rows'] if x['trait']=='bullet_share')['coefficient'],1.)
            c=o.b.read(root/'report/ITEM10_EIGHT_TRAIT_CALIBRATION.json')
            self.assertEqual(len(c['rows']),2)
            self.assertTrue(all(x['prediction_rule_uncertainty_included'] for x in c['rows']))
            ds=o.b.read(root/'report/ITEM11_DONOR_SUMMARY.json')
            self.assertEqual(ds['exposures'],n)
            self.assertEqual(ds['median_other_decisions'],20.)
            self.assertAlmostEqual(ds['mean_exposure_after_share'],.6)


if __name__=='__main__':unittest.main()

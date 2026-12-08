"""Independent dense-OLS and generated-composition checks for B1."""
from pathlib import Path
import sys,tempfile,unittest
from types import SimpleNamespace
from unittest.mock import patch
ROOT=Path(__file__).resolve().parent;sys.path.insert(0,str(ROOT))
import b_regions as b
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

def fixture(n=4800,groups=80):
    rng=np.random.default_rng(93218);chooser=np.repeat(np.arange(groups),n//groups);chooser[-1]=groups
    position=rng.integers(0,5,n);stage=rng.integers(0,8,n)
    data=dict(chooser=chooser,y=rng.binomial(1,.08+.07*(position>=2)),
        board=np.array([-400,-200,0,200,400])[position],position=position,stage=stage,
        ply=np.array([2,5,7,9,15,30,55,95])[stage],gap=rng.normal(0,400,n),
        clock_c=rng.uniform(0,300,n),clock_d=rng.uniform(5,300,n),premium=np.exp(rng.uniform(0,4,n)),
        rd_c=np.exp(rng.uniform(2,5,n)),rd_d=np.exp(rng.uniform(2,5,n)),month_code=rng.integers(0,24,n),speed_code=rng.integers(1,5,n))
    for name in ('gap','clock_c','clock_d','premium','rd_c','rd_d'):
        data[name][rng.choice(n,90,replace=False)]=np.nan
    return pd.DataFrame(data)

def fit_frame(d):
    s,names,indices,mnames=b.first(d)
    f=b.solve([s],names,indices,mnames);meat=b.second(d,f)
    return f,{k:v*f['g']/(f['g']-1) for k,v in meat.items()}

class BRegionsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d=fixture();cls.fit,cls.cov=fit_frame(cls.d)

    def test_baseline_slice_exactly_preserves_frozen_design(self):
        old,_,_=b.frozen();X,n,ix=b.design(self.d);ox,on,oi=old.design(self.d)
        np.testing.assert_array_equal(X[:,ix['baseline']],ox[:,oi['column1']])
        self.assertEqual([n[j] for j in ix['baseline']],[on[j] for j in oi['column1']])
        self.assertEqual(self.fit['n'],4800);self.assertEqual(self.fit['g'],81)
        self.assertEqual(self.fit['within_n'],4799)

    def test_only_baseline_replay_and_one_new_model_are_fitted(self):
        X,names,indices=b.design(self.d)
        self.assertEqual(tuple(indices),('baseline','three_regions'))
        self.assertEqual(tuple(self.fit['fits']),('baseline','three_regions'))
        self.assertEqual(set(self.cov),{'baseline','three_regions'})
        self.assertNotIn('gap100',names)  # No unused pooled-gap companion block.
        self.assertEqual(X.shape[1],120)
        new_names=self.fit['fits']['three_regions']['names']
        self.assertIn('stage_41_80:modestly_worse',new_names)
        self.assertIn('gap100:modestly_worse',new_names)
        self.assertIn('log1p_clock_c:modestly_worse',new_names)

    def test_dense_chooser_dummy_covariance_oracle_all_models(self):
        X,names,indices=b.design(self.d);ids=self.d.chooser.to_numpy();dummy=np.eye(ids.max()+1)[ids]
        y=100*self.d.y.to_numpy(float)
        for name,ix in indices.items():
            W=X[:,ix];D=np.column_stack([W,dummy]);scale=np.sqrt(np.sum(D*D,axis=0));scale[scale<1e-12]=1
            DS=D/scale;bread=np.linalg.pinv(DS.T@DS,rcond=1e-10)/scale[:,None]/scale[None,:]
            beta=bread@(D.T@y);residual=y-D@beta
            scores=np.zeros((dummy.shape[1],D.shape[1]));np.add.at(scores,ids,D*residual[:,None])
            cov=bread@(scores.T@scores)@bread*len(scores)/(len(scores)-1)
            np.testing.assert_allclose(self.fit['fits'][name]['beta'],beta[:len(ix)],rtol=2e-6,atol=2e-6)
            np.testing.assert_allclose(self.cov[name][:len(ix),:len(ix)],cov[:len(ix),:len(ix)],rtol=2e-5,atol=3e-6)

    def test_counterfactual_rates_recompute_all_clock_interactions(self):
        X,_,indices=b.design(self.d)
        for name in b.MODELS:
            model=b.Model(name,self.fit,self.cov[name]);beta=self.fit['fits'][name]['beta']
            for position in range(5):
                cf=self.d.copy();cf['position']=position;XC,_,_=b.design(cf)
                direct=100*self.d.y.mean()+np.mean(XC[:,indices[name]]-X[:,indices[name]],axis=0)@beta
                self.assertAlmostEqual(model.rate(position).v,direct,places=9)
        # Holding clock-region columns fixed is a different estimand.
        model=b.Model('three_regions',self.fit,self.cov['three_regions']);cf=self.d.copy();cf['position']=0
        XC,n,ix=b.design(cf);bad=XC.copy()
        for j,label in enumerate(n):
            if ':competitive' in label or ':modestly_worse' in label or ':clearly_worse' in label:
                if label.startswith(('log1p_clock','missing_clock')):bad[:,j]=X[:,j]
        wrong=100*self.d.y.mean()+np.mean(bad[:,ix['three_regions']]-X[:,ix['three_regions']],axis=0)@self.fit['fits']['three_regions']['beta']
        self.assertGreater(abs(wrong-model.rate(0).v),1e-5)

    def test_joint_moment_influence_matches_cluster_weight_refit(self):
        _,engine,_=b.frozen();X,n,indices=b.design(self.d);M,mnames=b.moments(self.d,X,n)
        start,count=engine.grouped(self.d.chooser.to_numpy());y=100*self.d.y.to_numpy(float)
        xd=X.copy();yd=y.copy();engine.demean(xd,yd,start,count)
        name='three_regions';ix=indices[name];f=self.fit['fits'][name];W=xd[:,ix]
        score=np.add.reduceat(W*(yd-W@f['beta'])[:,None],start,axis=0)
        moment=(np.add.reduceat(M,start,axis=0)-count[:,None]*self.fit['mean_m'])/len(y)
        influence=np.column_stack([score@f['bread'],moment]);model=b.Model(name,self.fit,self.cov[name])
        base=model.baseline('clearly_worse')
        targets=[model.rate(0),model.rate(4)-model.rate(0),-model.stage(6,'clearly_worse')/base]
        for group in (0,29,80):
            eps=1e-4;values=[]
            for sign in (1,-1):
                weights=np.ones(len(y));weights[start[group]:start[group]+count[group]]+=sign*eps
                ff=engine.solve(W.T@(weights[:,None]*W),W.T@(weights*yd));ff['names']=f['names']
                fit=dict(self.fit);fit['fits']=dict(self.fit['fits'],three_regions=ff);fit['mean_m']=M.T@weights/weights.sum()
                mm=b.Model(name,fit,self.cov[name]);bb=mm.baseline('clearly_worse')
                values.append([mm.rate(0).v,(mm.rate(4)-mm.rate(0)).v,(-mm.stage(6,'clearly_worse')/bb).v])
            numeric=(np.array(values[0])-np.array(values[1]))/(2*eps)
            analytic=np.array([influence[group]@target.g for target in targets])
            np.testing.assert_allclose(numeric,analytic,rtol=3e-5,atol=2e-6)

    def test_chooser_complete_shards_equal_full_fit_and_covariance(self):
        chunks=[self.d[self.d.chooser%3==i].reset_index(drop=True) for i in range(3)]
        first=[b.first(d) for d in chunks];f=b.solve([x[0] for x in first],*first[0][1:]);parts=[b.second(d,f) for d in chunks]
        for name in b.MODELS:
            np.testing.assert_allclose(f['fits'][name]['beta'],self.fit['fits'][name]['beta'],atol=2e-7)
            cov=sum(p[name] for p in parts)*f['g']/(f['g']-1)
            np.testing.assert_allclose(cov,self.cov[name],atol=1e-7)

    def test_authenticated_panel_projection_and_ply_guard(self):
        d=self.d.head(12);source=dict(chooser_user_id=d.chooser,disconnected_user_id=np.arange(12)+1000,
          outcome_kind_draw=d.y,engine_eval_cp_disconnected=d.board,ply_count=d.ply,api_speed=['blitz']*12,
          chooser_elo=np.full(12,1500),disconnected_elo=np.full(12,1520),chooser_clock_last_obs_s=d.clock_c,
          disconnected_clock_last_obs_s=d.clock_d,chooser_win_premium_v2=d.premium,chooser_pre_rd_v2=d.rd_c,disconnected_pre_rd_v2=d.rd_d)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src=root/'source.parquet';pq.write_table(pa.table(source),src)
            record=dict(path=str(src),rows=12,month='2023-11')
            out=Path(b._project((record,root/'out.parquet','test',.5,[])))
            projected=pq.read_table(out).to_pandas();self.assertEqual(len(projected),12)
            np.testing.assert_array_equal(projected.stage,d.stage)
            source['ply_count']=np.zeros(12);pq.write_table(pa.table(source),src)
            with self.assertRaisesRegex(RuntimeError,'source definitions'):b._project((record,root/'bad.parquet','bad',.5,[]))

    def test_report_contains_requested_three_region_contrasts(self):
        rows,coefs=b.reports(self.fit,self.cov)
        main=[r for r in rows if r['model']=='three_regions']
        self.assertEqual(sum(r['panel']=='A_rates' for r in main),5)
        self.assertEqual(sum(r['panel']=='B_stage' for r in main),21)
        self.assertEqual(sum(r['panel']=='C_gap' for r in main),15)
        self.assertEqual(sum(r['panel']=='C_difference' for r in main),5)
        self.assertEqual(sum(r['panel']=='clocks' for r in main),6)
        self.assertTrue(all(r.get('status')=='ESTIMATED' for r in main))

    def test_paper_tables_show_two_regions_and_reserve_the_middle(self):
        rows,coefficients=b.reports(self.fit,self.cov)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);b.write_tables(root,rows,coefficients)
            a=pd.read_csv(root/'B1_PANEL_A.csv');bb=pd.read_csv(root/'B1_PANEL_B.csv');c=pd.read_csv(root/'B1_PANEL_C.csv')
            self.assertEqual(len(a[a.panel=='A_rates']),5)
            self.assertEqual(set(bb.loc[bb.panel=='B_stage','region']),{'competitive','clearly_worse'})
            self.assertEqual(len(bb[bb.panel=='B_stage']),14)
            self.assertEqual(set(c.loc[c.panel=='C_gap','region']),{'competitive','clearly_worse'})
            self.assertEqual(len(c[c.panel=='C_gap']),10)
            self.assertEqual(len(c[c.panel=='C_difference']),5)
            self.assertNotIn('modestly_worse',set(bb.region));self.assertNotIn('modestly_worse',set(c.region))
            reserved=pd.read_csv(root/'RESERVE/B1_MODESTLY_WORSE.csv')
            self.assertTrue(len(reserved)>0);self.assertEqual(set(reserved.region),{'modestly_worse'})
            all_main=pd.read_csv(root/'B1_ALL_CONTRASTS.csv')
            self.assertEqual(set(all_main.model),{'three_regions'})
            self.assertFalse(any(x in str(root_file) for root_file in root.rglob('*') for x in ('without_x','pooled_gap')))

    def test_complete_synthetic_orchestration_and_cache(self):
        d=self.d;old,_,_=b.frozen()
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);panels=[]
            for month,label in enumerate(old.MONTHS):
                z=d[d.month_code==month]
                # Missing raw gaps are represented by a missing opponent rating.
                source=dict(chooser_user_id=z.chooser,disconnected_user_id=z.index.to_numpy()+10000,
                  outcome_kind_draw=z.y,engine_eval_cp_disconnected=z.board,ply_count=z.ply,
                  api_speed=[old.SPEEDS[x] for x in z.speed_code],chooser_elo=np.full(len(z),1500.),
                  disconnected_elo=1500+z.gap.to_numpy(),chooser_clock_last_obs_s=z.clock_c,
                  disconnected_clock_last_obs_s=z.clock_d,chooser_win_premium_v2=z.premium,
                  chooser_pre_rd_v2=z.rd_c,disconnected_pre_rd_v2=z.rd_d)
                path=root/(label+'.parquet');pq.write_table(pa.table(source),path)
                panels.append(dict(path=str(path),month=label,rows=len(z),bytes=path.stat().st_size,sha256=b.sha(path)))
            ref=root/'baseline.json';ff=self.fit['fits']['baseline'];kk=len(ff['names'])
            b.save(ref,dict(n=len(d),g=self.fit['g'],grants=self.fit['grants'],names=ff['names'],beta=ff['beta'],covariance=self.cov['baseline'][:kk,:kk]))
            gate=b.baseline_gate
            args=SimpleNamespace(workers=2,memory_gb=4,project=root,primary_package=root,parent=root)
            with patch.object(b,'N_EXPECTED',len(d)),patch.object(b,'G_EXPECTED',self.fit['g']),patch.object(b,'Y_EXPECTED',self.fit['grants']),patch.object(b,'baseline_gate',side_effect=lambda f,c:gate(f,c,ref)):
                result=b.run_family(args,dict(panels=panels,authors=[]),root/'output')
                self.assertEqual(result['status'],'COMPLETE')
                b.run_family(args,dict(panels=panels,authors=[]),root/'output')
                (root/'output/PRIVATE/PARTITIONS.json').unlink()
                b.run_family(args,dict(panels=panels,authors=[]),root/'output')
                self.assertEqual(len(list((root/'output/PRIVATE').glob('by_chooser.unreceipted.*'))),1)
            report=root/'output/report'
            self.assertTrue(all(r['reused'] for r in b.load(report/'B1_TIMINGS.json')))
            self.assertEqual(b.load(report/'B1_BASELINE_REPLAY.json')['status'],'PASSED')
            self.assertEqual(len(pd.read_csv(report/'B1_PANEL_A.csv')),10)
            self.assertEqual(len(pd.read_csv(report/'B1_CLOCKS.csv')),4)
            self.assertEqual(set(pd.read_csv(report/'B1_MODEL_SUMMARY.csv').model),{'baseline','three_regions'})

if __name__=='__main__':unittest.main()

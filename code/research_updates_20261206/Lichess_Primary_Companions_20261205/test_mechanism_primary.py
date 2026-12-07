"""Primary item 6: dense independent FWL and cross-role covariance oracles."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'runtime/code'))
sys.path.insert(0, str(ROOT))
os.environ['UNIFORM90_WORKERS'] = '2'
os.environ['UNIFORM90_MEMORY_GIB'] = '3'

import mechanism_primary as act
from mechanism_primary import b, kernel, np, pa, pq, col


def fixture(root, n=3200):
    rng = np.random.default_rng(812)
    person = rng.integers(1,240,n); opponent = rng.integers(241,480,n)
    z = rng.uniform(.001,.2,n); received = rng.random(n) < (.15 + 2*z)
    reached = rng.random(n) < .8
    y = (rng.random(n) < (.07 + .06*received)) & reached
    start = int(b.c.phase_inputs.core.STARTS[6]) + rng.integers(0,60,n)*b.DAY + rng.integers(0,24,n)*3600000
    fair = rng.integers(0,10,n); kind = np.minimum(fair,rng.binomial(2,.05,n)); sup = rng.random(n) > .1
    data = dict(row_id=np.arange(n),game_id=['g'+str(k).zfill(7) for k in range(n)],
      recipient_id=person,opponent_id=opponent,archive_start_ms=start,anchor_ms=start+30000,
      month_code=np.full(n,6),tc_base_s=np.full(n,300),tc_inc_s=np.zeros(n),
      recipient_rating=rng.integers(1300,1600,n),opponent_rating=rng.integers(1300,1600,n),
      received=received,y=y,reached=reached,fair_90=fair,kind_90=kind,
      disconnect_90=rng.integers(0,10,n),receipt_90=rng.binomial(2,.04,n),claim_90=rng.integers(0,10,n),
      pre_games_90d=rng.integers(10,300,n),environment_supported=sup,
      log_opponent_games90=np.where(sup,rng.normal(4,.5,n),np.nan),
      opponent_observed_disconnect_rate=np.where(sup,rng.uniform(.01,.05,n),np.nan),
      opponent_observed_chooser_rate=np.where(sup,rng.uniform(.01,.05,n),np.nan))
    score = dict(row_id=np.arange(n),n_A=rng.integers(5,100,n),counterparts_A=rng.integers(2,5,n),expected_A=rng.uniform(.01,.04,n),adjusted_A=z)
    src=root/'source.parquet'; sc=root/'scores.parquet'
    pq.write_table(pa.table(data),src); pq.write_table(pa.table(score),sc)
    return src,sc


class PrimaryMechanismTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.root = Path(self.temp.name)
    def tearDown(self): self.temp.cleanup()
    def test_band_boundaries_and_centering(self):
        board=np.array([-100,-1,0,99,100,299,300,10000])
        band,mods=act.act_modifiers(board,np.arange(1,9),np.arange(8,0,-1))
        np.testing.assert_array_equal(band,[0,0,1,1,2,2,3,3])
        np.testing.assert_array_equal(np.sum(mods[:4],axis=0),np.ones(8))
        self.assertAlmostEqual(mods[4].mean(),0);self.assertAlmostEqual(mods[5].mean(),0)
        with self.assertRaises(RuntimeError):act.act_modifiers([-101],[1],[1])
    def test_covariance_cross_roles_and_dates(self):
        rng=np.random.default_rng(122);n=40
        actors=dict(row_id=np.arange(n),recipient_id=rng.integers(0,8,n),opponent_id=rng.integers(0,8,n),date=rng.integers(0,7,n))
        actors['opponent_id'][actors['recipient_id']==actors['opponent_id']]+=10
        score=rng.normal(size=(n,3));i,j,d=actors['recipient_id'],actors['opponent_id'],actors['date']
        dep=(i[:,None]==i)|(i[:,None]==j)|(j[:,None]==i)|(j[:,None]==j)|(d[:,None]==d)
        np.testing.assert_allclose(act.meat_factory(actors,self.root)(score),score.T@dep@score,atol=1e-10)
    def test_panel_join_preserves_roles_and_payoff_identities(self):
        n=48;ids=np.arange(n);src=self.root/'q.parquet'
        pq.write_table(pa.table(dict(row_id=ids,game_id=['g'+str(i) for i in ids],
            recipient_id=ids+100,opponent_id=ids+200,received=ids%2==0)),src)
        panel=dict(game_id=['g'+str(i) for i in ids],disconnected_user_id=ids+100,chooser_user_id=ids+200,
            kind_draw=ids%2==0,engine_eval_cp_disconnected=np.resize([-50,50,200,500],n),
            chooser_win_premium_v2=np.full(n,3.),chooser_draw_payoff_v2=np.full(n,1.),chooser_win_payoff_v2=np.full(n,4.),
            disconnected_color=np.where(ids%2==0,'white','black'),white_win_premium_v2=np.full(n,5.),black_win_premium_v2=np.full(n,7.),
            white_draw_ratingdiff_v2=np.full(n,2.),black_draw_ratingdiff_v2=np.full(n,-2.),
            white_win_ratingdiff_v2=np.full(n,7.),black_win_ratingdiff_v2=np.full(n,5.))
        tab=pa.table(panel);records=[]
        for j in range(24):
            path=self.root/('p'+str(j)+'.parquet');pq.write_table(tab.slice(2*j,2),path);records.append(dict(path=str(path)))
        a=SimpleNamespace(memory_gb=3,material_panels=records)
        run=self.root/'joined';run.mkdir()
        f=act.prepare_features(a,run,'synthetic_features',src)
        np.testing.assert_array_equal(col(f,'row_id'),ids)
        np.testing.assert_array_equal(col(f,'recipient_benefit'),np.where(ids%2==0,5.,7.))
        bad=tab.slice(0,2).set_column(tab.schema.get_field_index('kind_draw'),'kind_draw',pa.array([False,False]))
        pq.write_table(bad,records[0]['path']);other=self.root/'badjoin';other.mkdir()
        with self.assertRaisesRegex(RuntimeError,'role or receipt'):
            act.prepare_features(a,other,'synthetic_bad_features',src)
    def test_primary_act_system_against_dense_fwl(self):
        src,sc=fixture(self.root);a=SimpleNamespace(workers=2,memory_gb=3);run=self.root/'run';run.mkdir()
        n=b.rows(src);rng=np.random.default_rng(12)
        board=np.resize([-50,50,200,500],n);giver=rng.uniform(3,15,n);recipient=rng.uniform(3,15,n)
        f=self.root/'act.parquet'
        pq.write_table(pa.table(dict(row_id=np.arange(n),board_cp=board,giver_cost=giver,recipient_benefit=recipient)),f)
        result=b.read(act.fit_act(a,run,'synthetic',src,sc,f)/'result.json')
        self.assertEqual(len(result['first_stages']),6);self.assertEqual(len(result['estimates']),7)
        expected=[x.replace('log_volume_30','log_volume_90') for x in kernel.frozen.r.X0]+list(kernel.frozen.r.ENV)+['env_supported','giver_cost_5','recipient_benefit_5','band_1','band_2','band_3']
        self.assertEqual(result['estimates'][0]['controls'],expected)
        self.assertEqual(result['estimates'][0]['history'],'uniform90_gap0')
        self.assertNotIn('z',expected)
        oracle=self.root/'oracle';oracle.mkdir()
        job=kernel.job_for(run,'synthetic','oracle',src,sc,legacy=False)
        value,groups,actors,targets,meta,events=kernel.build_buffer(job,oracle)
        _,mods=act.act_modifiers(board,giver,recipient);mods=np.column_stack(mods)
        nuisance=np.column_stack([value[:,len(targets):],mods[:,1:]])
        for group in groups:
            _,inverse=np.unique(group,return_inverse=True)
            nuisance=np.column_stack([nuisance,np.eye(inverse.max()+1)[inverse]])
        Y=col(src,'y');D=col(src,'received')[:,None]*mods;Z=col(sc,'adjusted_A')[:,None]*mods
        T=np.column_stack([Y,D,Z]);R=T-nuisance@np.linalg.lstsq(nuisance,T,rcond=1e-10)[0]
        beta=np.linalg.solve(R[:,7:].T@R[:,1:7],R[:,7:].T@R[:,0])
        np.testing.assert_allclose(result['system'][0]['coefficients'],beta,rtol=2e-7,atol=2e-7)
        # Independent full-row dependency matrix verifies the joint covariance,
        # including the well-ahead-minus-near-equal contrast.
        zz=R[:,7:];dd=R[:,1:7];error=R[:,0]-dd@beta
        bread=np.linalg.inv(zz.T@dd)
        influence=(zz*error[:,None])@bread.T
        i,j,d=actors['recipient_id'],actors['opponent_id'],actors['date']
        dep=(i[:,None]==i)|(i[:,None]==j)|(j[:,None]==i)|(j[:,None]==j)|(d[:,None]==d)
        V=influence.T@dep@influence
        np.testing.assert_allclose(result['system'][0]['covariance_matrix'],V,rtol=2e-6,atol=2e-8)
        w=np.array([-.5,-.5,0,1,0,0]);contrast=result['estimates'][-1]
        self.assertAlmostEqual(contrast['coefficient'],100*w@beta,6)
        if w@V@w>0:self.assertAlmostEqual(contrast['standard_error'],100*np.sqrt(w@V@w),6)


if __name__=='__main__':unittest.main()

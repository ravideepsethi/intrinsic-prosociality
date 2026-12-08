"""Synthetic primary-row selection, paired inference, FE and material checks."""
from pathlib import Path
from types import SimpleNamespace
import tempfile,sys,unittest
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'runtime/code'))
import modules_primary as p

def synthetic_frames(n=12800,primary_n=12000):
    rng=np.random.default_rng(51205);ids=np.arange(n,dtype=np.int64)
    keep=ids<primary_n;speed=np.array(['bullet','blitz','rapid','classical'])[ids%4]
    ir=np.array([1000,1400,1800,2200])[(ids//4)%4]+rng.normal(0,25,n)
    jr=ir+rng.normal(0,50,n);z=rng.normal(0,.04,n)
    received=rng.binomial(1,1/(1+np.exp(-12*z)))
    fair=np.where(ids%3==0,0,rng.integers(1,8,n));kind=np.where(ids%3==2,rng.integers(1,3,n),0)
    kind=np.minimum(kind,fair)
    recipient=ids//3;recipient[:300]=ids[:300]+100000
    q=dict(row_id=ids,game_id=np.array(['g'+str(i) for i in ids]),uniform_keep=keep,
      legacy_primary=ids%2==0,legacy_fair_90=np.full(n,99),legacy_kind_90=np.full(n,99),
      recipient_id=recipient,opponent_id=ids+n,received=received,y=rng.binomial(1,.13+.06*received),
      reached=rng.binomial(1,.72,n),recipient_rating=ir,opponent_rating=jr,
      speed=speed,month_code=np.zeros(n,np.int64),tc_base_s=np.array([60,180,600,1800])[ids%4],
      tc_inc_s=np.zeros(n,np.int64),archive_start_ms=1706745600000+rng.integers(0,28*24,n)*3600000,
      anchor_ms=np.full(n,1706745600000),fair_90=fair,kind_90=kind,
      disconnect_90=rng.poisson(4,n),receipt_90=rng.poisson(2,n),claim_90=rng.poisson(5,n),
      pre_games_90d=rng.poisson(120,n),pre_games_30d=rng.poisson(35,n),
      prior_choice_any_panel=ids%2==0,environment_supported=rng.random(n)>.12,
      log_opponent_games90=rng.normal(4,1,n),opponent_observed_disconnect_rate=rng.uniform(0,.1,n),
      opponent_observed_chooser_rate=rng.uniform(0,.1,n))
    s=dict(row_id=ids,n_A=np.full(n,20),n_B=np.where(ids%5==0,4,8),n_C=np.full(n,12),
      counterparts_A=rng.integers(5,18,n),expected_A=rng.uniform(0,.05,n),adjusted_A=z,
      counterparts_B=rng.integers(2,8,n),expected_B=rng.uniform(0,.05,n),adjusted_B=z+rng.normal(0,.02,n))
    return q,s

class PrimaryTests(unittest.TestCase):
    def test_primary_selection_plans(self):
        self.assertNotIn('legacy',p.repeated_where())
        self.assertIn('WHERE uniform_keep',p.repeated_where())
        for family,tag,where in p.subgroup_specs():self.assertNotIn('legacy',where)
        self.assertEqual(sum(1 for x in p.subgroup_specs() if x[0]=='prior'),3)

    def test_material_boundaries_and_validation(self):
        self.assertEqual([p.neutral(x) for x in [None,-4,-3,0,3,4]],[False,False,True,True,True,False])
        board=p.chess.Board();fen=board.fen()
        self.assertEqual(p.material_from_fen(fen,0),(0,'valid'))
        self.assertEqual(p.material_from_fen(fen,1),(None,'ply_mismatch'))
        self.assertEqual(p.material_from_fen(' '.join(fen.split()[:4]),0),(None,'invalid_fen'))
        board.remove_piece_at(p.chess.A8);board.remove_piece_at(p.chess.A2)
        self.assertEqual(p.material_from_fen(board.fen(),0),(4,'valid'))

    def test_material_join_rejects_wrong_roles_and_preserves_boundaries(self):
        board=p.chess.Board();zero=board.fen();board.remove_piece_at(p.chess.A8);board.remove_piece_at(p.chess.A2)
        with tempfile.TemporaryDirectory() as td:
            root=Path(td);src=root/'q.parquet';panel=root/'p.parquet'
            q=dict(row_id=[0,1,2],game_id=['a','b','c'],recipient_id=[10,11,12],opponent_id=[20,21,22],
                   anchor_ms=[100,200,300],received=[0,1,0],y=[0,1,0],reached=[1,1,1],month_code=[0,0,0])
            z=dict(game_id=['a','b','c'],disconnected_user_id=[10,11,12],chooser_user_id=[20,21,22],
                   api_last_move_at_ms=[100,200,300],kind_draw=[0,1,0],engine_eval_cp_disconnected=[0,0,0],
                   fen_after_last_move=[zero,board.fen(),zero],ply_count=[0,0,1])
            pq.write_table(pa.table(q),src);pq.write_table(pa.table(z),panel)
            job=dict(source=str(src),panel=str(panel),month='2023-11',month_code=0,output=str(root/'valid'),conf='material_fixture')
            p.material_month(job)
            material=pq.read_table(root/'valid/material.parquet').to_pydict()
            self.assertEqual(material['material_neutral'],[True,False,False])
            self.assertEqual(material['material_status'],['valid','valid','ply_mismatch'])
            z['chooser_user_id'][1]=999;pq.write_table(pa.table(z),root/'bad.parquet')
            bad=dict(job,panel=str(root/'bad.parquet'),output=str(root/'bad_run'))
            with self.assertRaisesRegex(RuntimeError,'identity/label/board'):p.material_month(bad)

    def test_frozen_kernel_end_to_end(self):
        q,s=synthetic_frames();old_n=p.PRIMARY_N;p.PRIMARY_N=12000
        try:
            with tempfile.TemporaryDirectory() as td:
                root=Path(td);(root/'report').mkdir();src=root/'q.parquet';sc=root/'s.parquet'
                pq.write_table(pa.table(q),src);pq.write_table(pa.table(s),sc)
                a=SimpleNamespace(memory_gb=8,workers=2)
                p.models.fit_one(a,root,'synthetic_primary',src,sc,'primary_main','q.uniform_keep',legacy=False)
                p.run_items(a,root,'synthetic_primary',src,sc,[2,3,4,5,7])
                base=p.b.read(root/'PRIVATE/models/primary_main/result.json')['estimates'][0]
                self.assertEqual(base['n'],12000)
                before=p.b.read(root/'PRIVATE/models/primary_before_only/result.json')['estimates'][0]
                self.assertEqual(before['n'],9600)
                for name in ['with_environment','without_environment']:
                    balance=p.b.read(root/f'PRIVATE/models/primary_balance_{name}/result.json')
                    self.assertEqual(len(balance['joint_balance'][0]['traits']),8)
                    self.assertEqual(balance['estimates'][0]['history'],'uniform90_gap0')
                    self.assertNotIn('kind_ever_90',balance['estimates'][0]['controls'])
                result=p.b.read(root/'report/ITEM4_SUMMARY.json');self.assertEqual(result['supported_subgroups'],12)
                repeated=p.b.read(root/'report/ITEM7_SAMPLE.json');self.assertEqual(repeated['rows'],11700)
                self.assertEqual(repeated['recipients'],3900)
                for fn in ['ITEM2_PAIRED_CONTRASTS.csv','ITEM3_ENVIRONMENT_CONTRASTS.csv','ITEM5_PRIOR_CHOICE_CONTRASTS.csv','ITEM7_RECIPIENT_FE_CONTRASTS.csv']:
                    self.assertTrue((root/'report'/fn).stat().st_size>0)
        finally:p.PRIMARY_N=old_n

if __name__=='__main__':unittest.main()

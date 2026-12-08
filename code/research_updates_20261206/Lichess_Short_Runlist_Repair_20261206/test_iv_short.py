"""Retained IV scope, real frozen fits/covariance, cache and board-join tests."""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import importlib
import os
import sys
import tempfile
import unittest

import iv_short as iv


class ShortIVTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = iv.load_frozen(Path(os.environ['LICHESS_PRIMARY_PACKAGE']))
        cls.b, cls.m = cls.base.b, cls.base.m
        sys.path.insert(0, str(cls.base.ROOT))
        cls.old_modules = importlib.import_module('modules_primary')
        os.environ['UNIFORM90_WORKERS'] = '2'
        os.environ['UNIFORM90_FE_THREADS'] = '2'
        os.environ['UNIFORM90_MEMORY_GIB'] = '8'

    def production_primary_result(self):
        # Literal returned PRIMARY_REPLAY values, 28ff2f94046edc1a; not
        # manufactured estimates. Frozen PRIMARY_REFERENCE retains strings.
        rows = [('first_stage', 7.253784217066356, 0.024029314139243568),
                ('rf_y', 0.023339885495511855, 0.00409215972079191),
                ('rf_reached', -0.011155803674946741, 0.01281962991766313),
                ('iv_y', 0.32176150816009785, 0.05636795483664953)]
        return dict(estimates=[dict(term=term, coefficient=coefficient, standard_error=se,
                    n=9736412, row_set_sha256='1d23d176d2e2de730343e6caead2b8d15b440c838c10188c658d830eca8d961d',
                    history='uniform90_gap0', covariance='shared_account_OR_exposure_date_CR0')
                    for term,coefficient,se in rows])

    def test_production_replay_accepts_frozen_string_authority(self):
        reference=self.b.read(self.base.ROOT/'authority/PRIMARY_REFERENCE.json')
        self.assertTrue(all(isinstance(row['coefficient'],str) and isinstance(row['standard_error'],str)
                            for row in reference))
        result=self.production_primary_result()
        iv.validate_primary_result(self.base,result)
        for row in result['estimates']:
            row['coefficient']=str(row['coefficient'])
            row['standard_error']=str(row['standard_error'])
        iv.validate_primary_result(self.base,result)

    def test_production_replay_still_rejects_invalid_or_changed_values(self):
        for value in ('not numeric',None,'nan','inf','-inf','7.4'):
            with self.subTest(value=value):
                result=self.production_primary_result()
                result['estimates'][0]['coefficient']=value
                with self.assertRaisesRegex(RuntimeError,'Nonnumeric primary replay|Cached primary replay differs'):
                    iv.validate_primary_result(self.base,result)
        result=self.production_primary_result()
        result['estimates'][0]['n']=9736411
        with self.assertRaisesRegex(RuntimeError,'Cached primary row identities differ'):
            iv.validate_primary_result(self.base,result)

    def fixture(self, root):
        import numpy as np
        import pyarrow as pa
        import pyarrow.parquet as pq
        rng = np.random.default_rng(31962)
        n = 10000
        ids = np.arange(n, dtype=np.int64)
        z = rng.normal(0, .04, n)
        d = rng.binomial(1, 1 / (1 + np.exp(-12*z)))
        fair = np.where(ids % 3 == 0, 0, rng.poisson(2,n)+1)
        kind = np.where(ids % 3 == 2, 1, 0)
        rating = np.array([1100,1400,1800,2100])[(ids//4)%4] + rng.uniform(-15,15,n)
        cp = np.array([-100.,99.,100.,10000.])[ids%4]
        start = 1706745600000 + rng.integers(0,28*24,n)*3600000
        q = dict(row_id=ids, game_id=ids+50000, uniform_keep=ids<9600,
                 recipient_id=ids%2400, opponent_id=ids+20000,
                 received=d, y=rng.binomial(1,.12+.04*d), reached=rng.binomial(1,.7,n),
                 recipient_rating=rating, opponent_rating=rating+rng.normal(0,35,n),
                 month_code=(ids//16)%4, tc_base_s=np.array([60,180,600,1800])[ids%4],
                 tc_inc_s=np.zeros(n,np.int64), archive_start_ms=start, anchor_ms=start+60000,
                 fair_90=fair, kind_90=kind, disconnect_90=rng.poisson(4,n),
                 receipt_90=rng.poisson(2,n), claim_90=rng.poisson(5,n), pre_games_90d=rng.poisson(120,n),
                 prior_choice_any_panel=ids%2==0, environment_supported=ids>=400,
                 log_opponent_games90=rng.normal(4,1,n),
                 opponent_observed_disconnect_rate=rng.uniform(0,.1,n),
                 opponent_observed_chooser_rate=rng.uniform(0,.1,n),
                 speed=np.array(['bullet','blitz','rapid','classical'])[ids%4])
        s = dict(row_id=ids,n_A=np.full(n,20),n_B=np.where(ids<8000,8,4),n_C=np.full(n,10),
                 counterparts_A=rng.integers(10,19,n),expected_A=rng.uniform(0,.05,n),adjusted_A=z,
                 counterparts_B=np.full(n,5),expected_B=rng.uniform(0,.05,n),adjusted_B=z+rng.normal(0,.015,n))
        p = dict(game_id=q['game_id'], disconnected_user_id=q['recipient_id'], chooser_user_id=q['opponent_id'],
                 api_last_move_at_ms=q['anchor_ms'],kind_draw=d,engine_eval_cp_disconnected=cp,
                 engine_eval_cp_disconnected_raw=np.where(cp==10000,np.nan,cp),engine_eval_is_mate=cp==10000)
        src, sc, panel = root/'source.parquet',root/'scores.parquet',root/'panel.parquet'
        for values,path in ((q,src),(s,sc),(p,panel)):
            pq.write_table(pa.table(values),path)
        f = iv.Fits.__new__(iv.Fits)
        f.args = SimpleNamespace(workers=2,memory_gb=8,skip_position_split=False)
        f.auth = dict(panels=[dict(path=str(panel))])
        f.out=root/'fits';f.out.mkdir()
        f.b,f.m,f.models=self.b,self.m,self.base.models
        f.base=SimpleNamespace(PRIMARY_N=9600,ROOT=self.base.ROOT)
        f.source,f.scores=src,sc
        f.old_run=root/'nonexistent_old';f.old_conf='old_test';f.conf='short_test'
        f.results={};f.origins={};f.old_modules=self.old_modules
        f.primary_source,f.primary_scores=f.models.sample(f.args,f.out,f.conf,src,sc,'primary_main',iv.PRIMARY_WHERE,legacy=False)
        return f,panel

    def test_retained_fits_use_primary_rows_and_joint_covariance(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as td:
            f,_=self.fixture(Path(td))
            primary=f.fit('primary_main')
            iv.environment_runs(f,primary)
            iv.earlier_runs(f)
            iv.experience_run(f)
            iv.position_run(f)
            f.export()
            for label in ('primary_balance_with_environment','primary_balance_without_environment'):
                r=f.results[label]
                self.assertEqual(len(r['estimates']),8)
                self.assertEqual(len(r['joint_balance'][0]['traits']),8)
                self.assertEqual(r['joint_balance'][0]['n'],9600)
                self.assertFalse(set(r['joint_balance'][0]['traits']) & set(r['joint_balance'][0]['controls']))
            self.assertEqual(f.results['primary_before_only']['estimates'][0]['n'],8000)
            self.assertEqual(f.results['primary_before_only']['estimates'][0]['row_set_sha256'],
                             f.results['primary_alltime_before_supported']['estimates'][0]['row_set_sha256'])
            for tag in ('primary_ever_prior_yes','primary_ever_prior_no','short_position_near_equal','short_position_ahead'):
                rows=f.results[tag]['estimates']
                self.assertEqual(rows[0]['n'],4800)
                self.assertTrue(all(r['history']=='uniform90_gap0' for r in rows))
                self.assertTrue(all(abs(r['score_sd']-self.m.SD)<1e-14 for r in rows))
                self.assertTrue(all(r['covariance']=='shared_account_OR_exposure_date_CR0' for r in rows))
                self.assertFalse(any('stake' in c or 'giver_cost' in c for c in rows[0]['controls']))
            import pandas as pd
            differences=pd.read_csv(f.out/'report/RUN9_POSITION_CONTRASTS.csv')
            self.assertEqual(set(differences.term),set(iv.TERMS))
            self.assertTrue(np.isfinite(differences.standard_error).all())
            self.assertFalse(any('recent_prior' in label or 'recipient_FE' in label for label in f.results))
            definition=self.b.read(f.out/'report/RUN9_DEFINITION.json')
            self.assertFalse(definition['stakes_added'])
            self.assertFalse(definition['score_interactions'])

    def test_subgroup_raw_single_query_partitions_and_raw_adjusted_units(self):
        import pandas as pd
        with tempfile.TemporaryDirectory() as td:
            f,_=self.fixture(Path(td))
            iv.subgroup_runs(f)
            counts=pd.read_csv(f.out/'report/RUN7_SUBGROUP_COUNTS.csv')
            estimates=pd.read_csv(f.out/'report/RUN7_SUBGROUP_FIRST_STAGES.csv')
            self.assertEqual(set(counts.groupby('family').n.sum()),{9600})
            self.assertEqual(len(estimates),15)
            self.assertEqual(sum(counts.n<2000),20)
            self.assertTrue((abs(estimates.score_sd-self.m.SD)<1e-14).all())
            row=estimates[estimates.subgroup=='speed_bullet'].iloc[0]
            db=self.b.connect(f.out/'check_raw',2)
            try:
                self.b.view(db,'q',f.source);self.b.view(db,'s',f.scores)
                expected=db.execute("SELECT covar_pop(adjusted_A,received)/var_pop(adjusted_A) FROM q JOIN s USING(row_id) WHERE uniform_keep AND speed='bullet'").fetchone()[0]*100*self.m.SD
            finally:db.close()
            self.assertAlmostEqual(row.raw_first_stage_pp,expected,places=10)

    def test_position_join_preserves_mates_boundary_and_rejects_role_mismatch(self):
        import pyarrow.parquet as pq
        import pyarrow as pa
        with tempfile.TemporaryDirectory() as td:
            f,panel=self.fixture(Path(td))
            source=iv.position_source(f.args,self.b,f.primary_source,f.auth['panels'],f.out,f.conf)
            cp=pq.read_table(source,columns=['recipient_position_cp']).column(0).to_numpy()
            self.assertEqual((cp==10000).sum(),2400)
            self.assertEqual((cp==100).sum(),2400)
            self.assertEqual((cp<100).sum(),4800)
            frame=pq.read_table(panel).to_pydict()
            frame['disconnected_user_id'][0]=-99
            pq.write_table(pa.table(frame),panel)
            with self.assertRaisesRegex(RuntimeError,'preserve every primary row'):
                iv.position_source(f.args,self.b,f.primary_source,f.auth['panels'],f.out/'bad','bad_conf')

    def test_old_model_cache_checks_bound_result_and_influence(self):
        with tempfile.TemporaryDirectory() as td:
            f,_=self.fixture(Path(td))
            f.fit('primary_ever_prior_yes',iv.PRIMARY_WHERE+' AND q.prior_choice_any_panel')
            # Use a real frozen stage as the old cache with its actual receipt.
            f.old_run=f.out;f.old_conf=f.conf
            f.results.clear();f.origins.clear()
            with mock.patch.object(f.models,'sample',side_effect=AssertionError('Cache hit must not select/refit')):
                job=f.fit('primary_ever_prior_yes',iv.PRIMARY_WHERE+' AND q.prior_choice_any_panel')
            self.assertEqual(f.origins[job['name']],'VALIDATED_ORIGINAL_COMPANIONS_CHECKPOINT')
            influence=Path(job['output'])/'influence_PRIVATE.parquet'
            with influence.open('ab') as file:file.write(b'corrupt')
            with self.assertRaisesRegex(RuntimeError,'checksum differs'):
                f.cached('primary_ever_prior_yes')

    def test_scope_skips_only_position_and_never_calls_broad_optional_runs(self):
        for skip in (False,True):
            with self.subTest(skip=skip),tempfile.TemporaryDirectory() as td:
                out=Path(td)
                fake=SimpleNamespace(args=SimpleNamespace(skip_position_split=skip),
                    base=SimpleNamespace(PRIMARY_N=9736412),source=out/'src',scores=out/'scores',
                    out=out,conf='test',old_run=out/'old',old_conf='old',b=self.b,
                    origins={},primary=mock.Mock(return_value={'name':'primary_main'}),export=mock.Mock())
                names=('environment_runs','earlier_runs','material_run','subgroup_runs','experience_run','position_run','existing_ols')
                patches={name:mock.Mock() for name in names}
                with mock.patch.object(iv,'Fits',return_value=fake), \
                        mock.patch.object(iv,'environment_share'),mock.patch.object(iv,'validated_result',return_value={'counts':'existing'}), \
                        mock.patch.multiple(iv,**patches):
                    result=iv.run_family(fake.args,{'files':[]},out)
                for name in names:
                    self.assertEqual(patches[name].call_count,0 if name=='position_run' and skip else 1)
                self.assertEqual(result['retained_runs'],[4,5,6,7,8]+([] if skip else [9]))

    def test_counts_material_boundary_and_primary_gate(self):
        import chess
        with tempfile.TemporaryDirectory() as td:
            f,_=self.fixture(Path(td))
            counts=iv.environment_share(f.args,self.b,f.source,f.out,f.conf,expected_n=9600,expected_people=2400)
            self.assertEqual(counts['unsupported_exposures'],400)
            optional=importlib.import_module('optional_primary')
            optional.donor_summary(f.args,f.out,f.conf,f.source,f.scores)
            donor=self.b.read(f.out/'report/ITEM11_DONOR_SUMMARY.json')
            self.assertEqual(donor['exposures'],9600)
            self.assertEqual(donor['median_other_decisions'],20)
            self.assertEqual(donor['mean_other_decisions'],20)
            self.assertAlmostEqual(donor['mean_exposure_after_share'],.5)
            self.assertAlmostEqual(donor['donor_link_after_share'],.5)
            self.assertEqual(self.old_modules.material_from_fen(chess.STARTING_FEN,0),(0,'valid'))
            self.assertEqual([self.old_modules.neutral(v) for v in (-4,-3,0,3,4)],
                             [False,True,True,True,False])
            f.fit('primary_main')
            with self.assertRaisesRegex(RuntimeError,'Cached primary row identities differ'):
                iv.validate_primary_result(self.base,f.results['primary_main'])


if __name__=='__main__':unittest.main()

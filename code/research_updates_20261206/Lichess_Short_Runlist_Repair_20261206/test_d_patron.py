import unittest, tempfile, hashlib, json
from pathlib import Path
import numpy as np
import pandas as pd
import duckdb
import d_patron as d
from unittest.mock import patch
from types import SimpleNamespace
from contextlib import ExitStack


class BadgeTests(unittest.TestCase):
    def test_full_run_family_executes_every_production_sql_statement(self):
        """Real-schema files, real authentication, both SQL pipelines and fits.

        Only frozen reference constants/hashes are replaced by fixture values;
        no SQL, estimator, authentication function, or cohort builder is mocked.
        """
        import synthetic_fixture_v101 as fx
        rng=np.random.default_rng(77321);day=86400000;anchor=1704067200000
        panel,users=fx.build_panel(groups=80)
        panel['opportunity_index']=panel.groupby('chooser_username_norm').cumcount()
        names=sorted(panel.chooser_username_norm.unique());ids={name:i+1 for i,name in enumerate(names)}
        counts={name:(int(rng.integers(14,19)),int(rng.integers(4,13))) for name in names}
        mask=[(k<counts[name][0]) or (18<=k<24) or (24<=k<24+counts[name][1])
              for name,k in zip(panel.chooser_username_norm,panel.opportunity_index)]
        panel=panel.loc[mask].copy()
        panel['chooser_user_id']=panel.chooser_username_norm.map(ids)
        panel['outcome_kind_draw']=panel.kind_draw.astype(int)
        panel['api_created_at_ms']=anchor+panel.opportunity_index*day
        snapshot=fx.build_snapshot(panel,users)
        age_days={name:int(rng.integers(500,4000)) for name in names}
        age_days[names[0]]=100  # Observed in D1; too young for any D2 opportunity.
        snapshot['created_at_ms']=[anchor-age_days[name]*day if returned else None
                                   for name,returned in zip(snapshot.username_norm,snapshot.returned)]
        snapshot['raw_user_json']=[json.dumps(dict(createdAt=int(created),disabled=False,patron=bool(patron))) if returned else None
                                   for created,returned,patron in zip(snapshot.created_at_ms,snapshot.returned,snapshot.patron)]
        snapshots=snapshot.set_index('username_norm')
        oracle=[]
        for name,g in panel.groupby('chooser_username_norm',sort=True):
            s=snapshots.loc[name]
            if not s.returned:continue
            g=g.loc[(g.api_created_at_ms-s.created_at_ms)/day>=365]
            fair=g.engine_eval_cp_disconnected>=-100;lost=g.engine_eval_cp_disconnected<=-300
            if fair.sum()<4 or lost.sum()<4:continue
            oracle.append(dict(chooser=ids[name],y=int(s.patron),match_cell=s.match_cell,
                ever_fair=int(g.loc[fair,'kind_draw'].any()),ever_losing=int(g.loc[lost,'kind_draw'].any()),
                rating100=g.chooser_elo.mean()/100,log_nf=np.log1p(fair.sum()),log_nl=np.log1p(lost.sum()),
                log_age=np.log1p(age_days[name])))
        expected=pd.DataFrame(oracle).sort_values('chooser').reset_index(drop=True)
        # Independently compute the exact reduced-model reference, including
        # cell dummy degrees of freedom and clustered influence aggregation.
        cells=pd.get_dummies(expected.match_cell).to_numpy(float)
        X=np.column_stack([expected[d.TARGETS+d.REDUCED].to_numpy(float),cells])
        n=len(expected);B=np.linalg.inv(X.T@X);beta=B@X.T@expected.y.to_numpy(float)
        residual=expected.y.to_numpy(float)-X@beta;influence=(X@B[:,:2])*residual[:,None]
        hc=influence.T@influence*n/(n-X.shape[1]);G=cells.shape[1]
        scores=cells.T@influence;cr=scores.T@scores*G/(G-1)*(n-1)/(n-X.shape[1])
        reference=dict(estimates=[dict(term=term,coefficient_pp=100*beta[j],HC1_se_pp=100*np.sqrt(hc[j,j]),cell_CR1_se_pp=100*np.sqrt(cr[j,j])) for j,term in enumerate(d.TARGETS)])
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);project=root/'project';project.mkdir();authority=root/'fixture_authority';authority.mkdir()
            paths={};snapshot.to_parquet(project/'snapshot.parquet',index=False);paths['snapshot']=project/'snapshot.parquet'
            acquisition=snapshot[['username_norm','match_cell','acquisition_role']]
            universe=snapshot[['username_norm','match_cell','ever_kind_any_state']].rename(columns={'username_norm':'chooser_id'})
            for key,data in [('acquisition',acquisition),('chooser',universe)]:
                paths[key]=project/(key+'.parquet');data.to_parquet(paths[key],index=False)
            cellsframe=universe.groupby('match_cell',sort=True).agg(n_kind=('ever_kind_any_state','sum'),n_total=('ever_kind_any_state','size')).reset_index()
            cellsframe['n_control_reservoir']=cellsframe.n_total-cellsframe.n_kind
            cellsframe['n_control_selected']=cellsframe.n_control_reservoir;cellsframe['missing_kind']=0
            cellsframe=cellsframe.drop(columns='n_total')
            paths['cell_diagnostics']=project/'cells.tsv';cellsframe.to_csv(paths['cell_diagnostics'],sep='\t',index=False)
            cellsframe.to_csv(authority/'original_sampling_cells.csv',index=False)
            paths['plan_summary']=project/'plan.json';paths['plan_summary'].write_text(json.dumps(dict(design_seed='fixture-full-run')))
            source_records=[dict(role=key,bytes=path.stat().st_size,sha256=d.sha(path)) for key,path in paths.items()]
            cfg=dict(inputs={r['role']:dict(path=str(paths[r['role']]),bytes=r['bytes'],sha256=r['sha256']) for r in source_records})
            digest=hashlib.sha256(json.dumps(cfg,sort_keys=True,separators=(',',':')).encode()).hexdigest()
            cfgpath=project/'derived/replication/patron_iv_coverage_v100_PRIVATE'/digest[:12]/'config_PRIVATE.json'
            d.save(cfgpath,cfg);d.save(authority/'badge_authority.json',dict(coverage_config=digest,source_records=source_records))
            d.save(authority/'tenure_reference.json',reference)
            accounts=project/'output/tenure_responsibility_v100/c539ba215e708b22/PRIVATE/accounts.parquet';accounts.parent.mkdir(parents=True)
            pd.DataFrame(dict(chooser=[ids[name] for name in names],username=names,first_ms=anchor)).to_parquet(accounts,index=False)
            panels=[]
            for month,g in panel.groupby('month',sort=True):
                path=project/('panel_'+month+'.parquet');g.to_parquet(path,index=False)
                panels.append(dict(month=month,path=str(path),sha256=d.sha(path),rows=len(g)))
            args=SimpleNamespace(project=project,workers=2,memory_gb=1.0)
            constants=dict(VENDOR=authority,ACCOUNT_SHA=d.sha(accounts),SNAPSHOT_SHA=d.sha(paths['snapshot']),
                MAIN_CHOOSERS=len(names),TENURE_ACCOUNTS=len(expected),TENURE_CELLS=G,
                SNAPSHOT_COUNTS=(len(snapshot),int(snapshot.returned.sum()),int(snapshot.patron.sum())))
            out=root/'result'
            with ExitStack() as stack:
                for key,value in constants.items():stack.enter_context(patch.object(d,key,value))
                result=d.run_family(args,dict(panels=panels),out)
            self.assertEqual(result['items'],dict(D1='COMPUTED',D2='COMPUTED'))
            got=pd.read_parquet(out/'PRIVATE/D2_FIXED_TENURE.parquet')
            np.testing.assert_array_equal(got.chooser,expected.chooser)
            for key in d.TARGETS+d.REDUCED:np.testing.assert_allclose(got[key],expected[key],rtol=1e-12,atol=1e-12)
            full=json.loads((out/'report/D2_FULL_CONTROLS.json').read_text())
            self.assertEqual(full['accounts'],len(expected));self.assertTrue(all('log_age' in fit['kept_names'] for fit in full['models']))
            badge=json.loads((out/'report/D1_BADGE_POPULATION.json').read_text())
            self.assertEqual(badge['accounts'],len(names));self.assertEqual(badge['selected_nonreturns'],int((~snapshot.returned).sum()))
            self.assertAlmostEqual(badge['available_profile_supported_Hajek_rate_percent'],100*snapshot.patron.sum()/snapshot.returned.sum())
            self.assertFalse(any((out/'report').glob('D3_*')))

    def test_failed_new_attempt_does_not_export_stale_estimates(self):
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);(out/'report').mkdir();stale=out/'report/D2_FULL_CONTROLS.json';stale.write_text('{"status":"COMPUTED"}')
            unrelated=out/'report/D3_EXISTING_RESULTS_NOT_RERUN.json';unrelated.write_text('{}')
            with patch.object(d,'authenticate_badges',side_effect=RuntimeError('fixture failure')):
                with self.assertRaisesRegex(RuntimeError,'fixture failure'):d.run_family(None,None,out)
            self.assertFalse(stale.exists())
            self.assertFalse(unrelated.exists())

    def test_frozen_feature_builder_reads_exact_files_and_overwrites_old_summaries(self):
        import synthetic_fixture_v101 as fx
        panel,users=fx.build_panel(groups=12);snapshot=fx.build_snapshot(panel,users)
        # Give old snapshot summaries an unmistakably obsolete rating. The
        # rebuilt feature columns, not these stale summaries, feed D2 controls.
        snapshot['mean_chooser_elo']=-1000
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);sp=root/'snapshot.parquet';pp=root/'panel.parquet';cache=root/'features.parquet'
            panel.to_parquet(pp,index=False);snapshot.to_parquet(sp,index=False)
            c=duckdb.connect();d.cb.build_cache(c,dict(snapshot=sp,stage07_glob=pp),cache)
            f=c.execute('SELECT * FROM '+d.pq(cache)+' ORDER BY username_norm').fetchdf();c.close()
            got=d.reset_full_panel_fields(f).set_index('username_norm')
            expected=panel.groupby('chooser_username_norm').chooser_elo.mean().sort_index()
            np.testing.assert_allclose(got.mean_chooser_elo.to_numpy(),expected.to_numpy())
            self.assertEqual(len(got),len(snapshot))
            self.assertTrue((got.total_opps==panel.groupby('chooser_username_norm').size()).all())

    def test_ipw_excludes_nonreturns_without_turning_them_into_zero(self):
        f=pd.DataFrame(dict(sampling_fraction=[1,.25,.25,.25,0],originally_selected=[True,True,True,False,False],
                            profile_returned=[True,True,False,False,False],patron=[1,0,None,None,None]))
        r=d.ipw_summary(f)
        self.assertAlmostEqual(r['available_profile_supported_Hajek_rate_percent'],20)
        self.assertEqual(r['selected_nonreturns'],1)
        self.assertEqual(r['unsupported_accounts'],1)
        np.testing.assert_allclose(r['sampled_support_nonresponse_envelope_percent'],[100/9,500/9])
        np.testing.assert_allclose(r['whole_known_universe_binary_bounds_percent'],[20,80])
        f.loc[2,'patron']=0
        with self.assertRaisesRegex(RuntimeError,'imputed'):d.ipw_summary(f)

    def test_original_sampling_membership_and_zero_support(self):
        with tempfile.TemporaryDirectory() as t:
            root=Path(t);seed='fixed';names=['control'+str(i) for i in range(6)]
            selected=sorted(names,key=lambda x:hashlib.sha256((seed+'|control|'+x).encode()).hexdigest())[:3]
            u=pd.DataFrame(dict(chooser_id=['giver']+names+['unsupported'],match_cell=['A']*7+['B'],ever_kind_any_state=[True]+[False]*7))
            a=pd.DataFrame(dict(username_norm=['giver']+selected,match_cell=['A']*4,acquisition_role=['kind']+['control']*3))
            s=a.copy();s['returned']=[True,True,False,True];s['patron']=[True,False,None,False]
            paths={}
            for name,frame in [('chooser',u),('acquisition',a),('snapshot',s)]:
                paths[name]=root/(name+'.parquet');frame.to_parquet(paths[name],index=False)
            paths['plan_summary']=root/'plan.json';paths['plan_summary'].write_text(json.dumps(dict(design_seed=seed)))
            paths['cell_diagnostics']=root/'cells.tsv'
            pd.DataFrame(dict(match_cell=['A','B'],n_kind=[1,0],n_control_reservoir=[6,1],n_control_selected=[3,0])).to_csv(paths['cell_diagnostics'],sep='\t',index=False)
            c=duckdb.connect()
            qa=d.sampling_tables(c,paths,expected=False)
            self.assertEqual(qa['returned'],3)
            self.assertEqual(c.execute("SELECT n_control_selected FROM cells WHERE match_cell='B'").fetchone()[0],0)
            # Membership, rather than only the matching cell count, is verified.
            wrong=next(x for x in names if x not in selected)
            a.loc[1,'username_norm']=wrong;s.loc[1,'username_norm']=wrong
            a.to_parquet(paths['acquisition'],index=False);s.to_parquet(paths['snapshot'],index=False)
            with self.assertRaisesRegex(RuntimeError,'selection'):d.sampling_tables(c,paths,expected=False)
            c.close()

    def test_tenure_reference_covariance_matches_full_dummy_ols(self):
        r=np.random.default_rng(347);n=300
        f=pd.DataFrame(dict(y=r.binomial(1,.2,n),match_cell=np.repeat(np.arange(6),50)))
        for col in d.TARGETS:f[col]=r.binomial(1,.3,n)
        for col in d.REDUCED:f[col]=r.normal(size=n)
        fit=d.baseline_fit(f)
        X=np.column_stack([f[d.TARGETS+d.REDUCED].to_numpy(float),pd.get_dummies(f.match_cell).to_numpy(float)])
        B=np.linalg.inv(X.T@X);beta=B@X.T@f.y.to_numpy(float);e=f.y.to_numpy(float)-X@beta
        V=(B@X.T)@np.diag(e**2)@(X@B)*n/(n-X.shape[1])
        np.testing.assert_allclose(fit['HC1_covariance_pp2'],V[:2,:2]*10000,rtol=1e-10,atol=1e-10)
        np.testing.assert_allclose([x['coefficient_pp'] for x in fit['estimates']],beta[:2]*100,rtol=1e-10)

    def test_full_controls_use_fixed_cohort_updated_counts_and_full_panel_compositions(self):
        r=np.random.default_rng(839);n=600
        f=pd.DataFrame(index=range(n))
        f['match_cell']=np.repeat(np.arange(8),75);f['patron']=r.binomial(1,.2,n);f['is_kind_role']=r.binomial(1,.3,n)
        f['ever_fair']=r.binomial(1,.3,n);f['ever_losing']=r.binomial(1,.2,n)
        f['nf']=r.integers(4,20,n);f['nl']=r.integers(4,20,n);f['nt']=f.nf+f.nl+2
        f['kf']=f.ever_fair;f['kl']=f.ever_losing
        f['log_age']=np.log1p(r.uniform(0,2500,n))
        for col in ['total_opps','total_kind_count','fair_opps','fair_kind_count','clearly_worse_opps','clearly_worse_kind_count','excluded_middle_opps','excluded_middle_kind_count','active_months','share_tournament','mean_chooser_elo','sd_chooser_elo']:
            f[col]=-999;f['panel_'+col]=r.uniform(1,20,n)
        f['panel_mean_chooser_elo']=r.uniform(900,2500,n)
        for col in ['account_age_days_at_query','days_since_seen_at_query','play_time_total_seconds','count_all','count_rated','count_win','count_loss','count_draw',
                    'current_bullet_rating','current_blitz_rating','current_rapid_rating','current_classical_rating','current_correspondence_rating',
                    'current_bullet_games','current_blitz_games','current_rapid_games','current_classical_games',
                    'share_eval_disconnected_better','share_eval_roughly_equal','share_eval_modestly_worse','share_eval_clearly_worse',
                    'mean_eval_capped600','share_fair','share_clearly_worse','share_fair_nonnegative','share_fair_costly',
                    'panel_mean_draw_payoff_fair','panel_mean_win_premium_fair','share_speed_bullet','share_speed_blitz','share_speed_rapid','share_speed_classical_long','share_speed_other',
                    'fair_costly_opps','fair_nonnegative_opps']:
            f[col]=r.uniform(1,10,n)
        f['ever_kind_fair_costly']=f.ever_fair;f['ever_kind_fair_nonnegative']=f.ever_fair
        f.loc[3,'current_bullet_rating']=np.nan
        reset=d.reset_full_panel_fields(f)
        np.testing.assert_array_equal(reset.mean_chooser_elo,f.panel_mean_chooser_elo)
        with tempfile.TemporaryDirectory() as t:
            out=Path(t);(out/'report').mkdir()
            models=d.tenure_full_models(f,out)
            self.assertTrue(all(x['model']['n']==n for x in models))
            self.assertTrue(all(x['model']['fixed_effect_levels']==8 for x in models))
            self.assertEqual(models[1]['coefficients'][0]['cell_t_df'],7)
            self.assertTrue(all('log_age' in model['kept_names'] for model in models))
            self.assertTrue(all('log_age' in model['model']['requested_regressors'] for model in models))
            self.assertEqual(models[0]['model']['standardization']['log_age']['mean'],f.log_age.mean())
            self.assertEqual(models[0]['model']['standardization']['log_fair_opps']['mean'],np.log1p(f.nf).mean())
            self.assertAlmostEqual(models[0]['model']['standardization']['mean_chooser_elo']['mean'],f.panel_mean_chooser_elo.mean())
            self.assertEqual(json.loads((out/'report/D2_FULL_CONTROLS.json').read_text())['all_post365_compositions'].split(';')[0],'NOT_RUN')
            with self.assertRaisesRegex(RuntimeError,'logged factual baseline'):
                d.tenure_full_models(f.drop(columns='log_age'),out)

if __name__=='__main__':unittest.main()

"""D1 original-design badge rate; D2 fixed-tenure-sample full-control fits.

No network, profile refresh, rematching, or replacement of unreturned outcomes.
Every account-level output containing identifiers stays under PRIVATE.
"""
from __future__ import annotations
from pathlib import Path
import sys, json, hashlib, math, csv
import numpy as np
import pandas as pd
import duckdb
from scipy import stats

ROOT = Path(__file__).resolve().parent
VENDOR = ROOT / 'vendor/d_patron'
sys.path.insert(0, str(VENDOR))
import patron_stage10_common as pc
import chooser_models_v101 as pm
import cache_builder_v101 as cb
import d_legacy_fit as lf

SNAPSHOT_SHA = 'f42f28a6540a65c0a83f0da488663b4adddf60d1001daeed556f1ffbb961e238'
ACCOUNT_SHA = '99580616f9fdf97cfe2f2ed28e75944556b3c98684934c92dae80da2c7191dfd'
MAIN_CHOOSERS = 3223436
TENURE_ACCOUNTS = 462569
TENURE_CELLS = 24
SNAPSHOT_COUNTS = (1305872, 1305683, 4896)
TARGETS = ['ever_fair', 'ever_losing']
REDUCED = ['rating100', 'log_nf', 'log_nl', 'log_age']

def require(ok, message):
    if not ok: raise RuntimeError(message)

def q(value): return "'" + str(value).replace("'", "''") + "'"
def pq(paths):
    if isinstance(paths, (str, Path)): paths = [paths]
    return 'read_parquet([' + ','.join(q(p) for p in paths) + '], union_by_name=true, hive_partitioning=false)'
def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''): h.update(block)
    return h.hexdigest()
def clean(x):
    if isinstance(x, dict): return {str(k): clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)): return [clean(v) for v in x]
    if isinstance(x, np.ndarray): return clean(x.tolist())
    if isinstance(x, np.generic): return clean(x.item())
    if isinstance(x, float) and not math.isfinite(x): return None
    return x
def save(path, value):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.partial')
    tmp.write_text(json.dumps(clean(value), indent=2, sort_keys=True, allow_nan=False) + '\n')
    tmp.replace(path)
def load(path): return json.loads(Path(path).read_text())
def one(c, sql):
    cur = c.execute(sql); return dict(zip([x[0] for x in cur.description], cur.fetchone()))
def copy(c, sql, path):
    path = Path(path); path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix('.partial.parquet'); tmp.unlink(missing_ok=True)
    c.execute('COPY (' + sql + ') TO ' + q(tmp) + ' (FORMAT PARQUET, COMPRESSION ZSTD)')
    tmp.replace(path)

def relocate(path, project):
    path = Path(path).expanduser(); project = Path(project)
    if not path.is_absolute(): return project / path
    if path.is_relative_to(project): return path
    require('lichess_kindness' in path.parts, 'Cannot relocate original badge input: ' + str(path))
    return project.joinpath(*path.parts[path.parts.index('lichess_kindness') + 1:])

def authenticate_badges(args, out):
    authority = load(VENDOR / 'badge_authority.json')
    cfgpath = args.project / 'derived/replication/patron_iv_coverage_v100_PRIVATE' / authority['coverage_config'][:12] / 'config_PRIVATE.json'
    cfg = load(cfgpath)
    require(hashlib.sha256(json.dumps(cfg, sort_keys=True, separators=(',', ':')).encode()).hexdigest() == authority['coverage_config'], 'Original profile acquisition configuration changed')
    paths = {}; records = []
    for ref in authority['source_records']:
        role = ref['role']; actual = cfg['inputs'][role]
        require((actual['bytes'], actual['sha256']) == (ref['bytes'], ref['sha256']), 'Badge source binding changed: ' + role)
        path = relocate(actual['path'], args.project)
        require(path.is_file() and path.stat().st_size == ref['bytes'] and sha(path) == ref['sha256'], 'Badge input missing or changed: ' + str(path))
        paths[role] = path; records.append(dict(role=role, path=str(path), sha256=ref['sha256'], bytes=ref['bytes']))
    require(sha(paths['snapshot']) == SNAPSHOT_SHA, 'Wrong August snapshot')
    save(out / 'PRIVATE/BADGE_INPUTS.json', records)
    save(out / 'report/D_PROFILE_AUTHORITY.json', [dict(role=r['role'], sha256=r['sha256'], bytes=r['bytes']) for r in records])
    return paths

def sampling_tables(c, paths, expected=True):
    """Reconstruct and audit the original, pre-rematching inclusion probability."""
    c.execute('CREATE OR REPLACE TEMP VIEW universe AS SELECT lower(trim(chooser_id)) username_norm,match_cell,ever_kind_any_state FROM ' + pq(paths['chooser']))
    c.execute('CREATE OR REPLACE TEMP VIEW acquisition AS SELECT lower(trim(username_norm)) username_norm,match_cell,acquisition_role FROM ' + pq(paths['acquisition']))
    c.execute('CREATE OR REPLACE TEMP VIEW snapshot AS SELECT * FROM ' + pq(paths['snapshot']))
    for v in ['universe', 'acquisition', 'snapshot']:
        n, distinct = c.execute('SELECT count(*),count(DISTINCT username_norm) FROM ' + v).fetchone()
        require(n == distinct, 'Duplicate original acquisition identity: ' + v)
    require(c.execute("SELECT count(*) FROM acquisition a LEFT JOIN universe u USING(username_norm) WHERE u.username_norm IS NULL OR a.match_cell IS DISTINCT FROM u.match_cell OR a.acquisition_role IS DISTINCT FROM CASE WHEN u.ever_kind_any_state THEN 'kind' ELSE 'control' END").fetchone()[0] == 0, 'Original acquisition role/cell changed')
    require(c.execute('SELECT count(*) FROM acquisition a FULL JOIN snapshot s USING(username_norm) WHERE a.username_norm IS NULL OR s.username_norm IS NULL OR a.match_cell IS DISTINCT FROM s.match_cell OR a.acquisition_role IS DISTINCT FROM s.acquisition_role').fetchone()[0] == 0, 'Snapshot/acquisition mismatch')
    c.execute('''CREATE OR REPLACE TEMP TABLE cells AS SELECT u.match_cell,
      count(*) FILTER(WHERE ever_kind_any_state)::BIGINT n_kind,
      count(*) FILTER(WHERE NOT ever_kind_any_state)::BIGINT n_control_reservoir,
      count(*) FILTER(WHERE NOT ever_kind_any_state AND a.username_norm IS NOT NULL)::BIGINT n_control_selected,
      count(*) FILTER(WHERE ever_kind_any_state AND a.username_norm IS NULL)::BIGINT missing_kind
      FROM universe u LEFT JOIN acquisition a USING(username_norm) GROUP BY u.match_cell''')
    require(c.execute('SELECT count(*) FROM cells WHERE missing_kind<>0 OR n_control_selected<>least(n_control_reservoir,3*n_kind)').fetchone()[0] == 0, 'Original sampling quotas differ')
    seed = load(paths['plan_summary'])['design_seed']
    c.execute("CREATE OR REPLACE TEMP TABLE ranked AS SELECT u.username_norm,u.match_cell,row_number() OVER(PARTITION BY u.match_cell ORDER BY sha256(" + q(seed) + " || '|control|' || u.username_norm),u.username_norm) rn FROM universe u WHERE NOT ever_kind_any_state")
    require(c.execute('SELECT count(*) FROM ranked r JOIN cells c USING(match_cell) LEFT JOIN acquisition a USING(username_norm) WHERE (r.rn<=c.n_control_selected) IS DISTINCT FROM (a.username_norm IS NOT NULL)').fetchone()[0] == 0, 'Original deterministic selection does not reproduce')
    c.execute('CREATE OR REPLACE TEMP VIEW recorded_cells AS SELECT * FROM read_csv_auto(' + q(paths['cell_diagnostics']) + ",delim='\t',header=true)")
    require(c.execute('SELECT count(*) FROM cells c FULL JOIN recorded_cells r USING(match_cell) WHERE c.match_cell IS NULL OR r.match_cell IS NULL OR c.n_kind IS DISTINCT FROM r.n_kind OR c.n_control_reservoir IS DISTINCT FROM r.n_control_reservoir OR c.n_control_selected IS DISTINCT FROM r.n_control_selected').fetchone()[0] == 0, 'Sampling cell receipt differs')
    qa = one(c, '''SELECT count(*) profiles,sum(returned::INTEGER) returned,sum(patron::INTEGER) patrons,
      count(*) FILTER(WHERE returned IS NULL OR (returned AND patron IS NULL) OR (NOT returned AND patron IS NOT NULL)) invalid FROM snapshot''')
    require(qa['invalid'] == 0, 'Missing badge outcomes were changed to zeros')
    if expected:
        require((qa['profiles'], qa['returned'], qa['patrons']) == SNAPSHOT_COUNTS, 'Original August outcome counts differ')
        got = c.execute('SELECT * FROM cells ORDER BY match_cell').fetchdf()
        ref = pd.read_csv(VENDOR / 'original_sampling_cells.csv')[list(got.columns)]
        pd.testing.assert_frame_equal(got, ref, check_dtype=False)
    return qa

def ipw_summary(frame):
    """No imputation for absent profiles; distinguish sampling from missingness."""
    d = frame.copy(); n = len(d)
    p = pd.to_numeric(d.sampling_fraction, errors='coerce').to_numpy(dtype=float, na_value=np.nan)
    selected = d.originally_selected.to_numpy(bool); returned = d.profile_returned.to_numpy(bool)
    y = pd.to_numeric(d.patron, errors='coerce').to_numpy(dtype=float, na_value=np.nan)
    support = np.isfinite(p) & (p > 0)
    require(not np.any(returned & (~selected | ~support | ~np.isfinite(y))), 'Observed badge outside supported selected frame')
    require(not np.any(~returned & np.isfinite(y)), 'Unreturned badge was imputed')
    observed = returned & support
    require(observed.any(), 'No observed supported badge outcomes')
    w = 1 / p[observed]; yw = float(np.dot(w, y[observed])); sw = float(w.sum())
    missing = selected & support & ~returned; missing_w = float((1 / p[missing]).sum())
    known_patron = int(y[observed].sum()); unknown = n - int(observed.sum())
    return dict(accounts=n, supported_accounts=int(support.sum()), unsupported_accounts=int((~support).sum()),
      selected_accounts=int(selected.sum()), observed_profiles=int(observed.sum()), observed_patrons=known_patron,
      selected_nonreturns=int(missing.sum()), raw_observed_rate_percent=100 * known_patron / observed.sum(),
      sum_observed_weights=sw, sum_nonreturn_weights=missing_w, maximum_weight=float(w.max()),
      kish_effective_accounts=float(sw**2 / np.dot(w, w)),
      available_profile_supported_Hajek_rate_percent=100 * yw / sw,
      sampled_support_nonresponse_envelope_percent=[100*yw/(sw+missing_w),100*(yw+missing_w)/(sw+missing_w)],
      whole_known_universe_binary_bounds_percent=[100*known_patron/n,100*(known_patron+unknown)/n],
      interpretation='The Hajek rate estimates badge holding among current main choosers within original acquisition support, subject to observed-profile response. The sampling-weight envelope only assigns missing selected outcomes 0 or 1; it is not a confidence interval or a full-population bound. Whole-universe binary bounds assign every unknown account 0 or 1 and do not assume sampling validity. No result describes all Lichess users or necessarily the payer.')

def d1(c, paths, out):
    qa = sampling_tables(c, paths)
    c.execute('''CREATE OR REPLACE TEMP TABLE population_badges AS SELECT d.*,u.match_cell,
      u.username_norm IS NOT NULL in_original_universe,a.username_norm IS NOT NULL originally_selected,
      coalesce(s.returned,FALSE) profile_returned,s.patron,
      CASE WHEN u.username_norm IS NULL THEN 0.0 WHEN u.ever_kind_any_state THEN 1.0
        ELSE c.n_control_selected*1.0/nullif(c.n_control_reservoir,0) END sampling_fraction
      FROM domain d LEFT JOIN universe u USING(username_norm) LEFT JOIN cells c USING(match_cell)
      LEFT JOIN acquisition a USING(username_norm) LEFT JOIN snapshot s USING(username_norm)''')
    d = c.execute('SELECT sampling_fraction,originally_selected,profile_returned,patron FROM population_badges').fetchdf()
    result = ipw_summary(d); require(result['accounts'] == MAIN_CHOOSERS, 'Wrong D1 current-main chooser domain')
    result.update(original_snapshot=qa, zero_probability_in_original_universe=int(c.execute('SELECT count(*) FROM population_badges WHERE in_original_universe AND sampling_fraction=0').fetchone()[0]),
                  outside_original_universe=int(c.execute('SELECT count(*) FROM population_badges WHERE NOT in_original_universe').fetchone()[0]))
    save(out/'report/D1_BADGE_POPULATION.json', dict(status='COMPUTED', **result))
    c.execute('SELECT * FROM cells ORDER BY match_cell').fetchdf().to_csv(out/'report/D1_ORIGINAL_SAMPLING_CELLS.csv',index=False)
    c.execute('''SELECT in_original_universe,originally_selected,profile_returned,sampling_fraction>0 positive_support,
      count(*) accounts,sum(patron::INTEGER) observed_patrons FROM population_badges GROUP BY ALL ORDER BY ALL''').fetchdf().to_csv(out/'report/D1_COVERAGE.csv',index=False)

def baseline_fit(frame):
    d = {k: frame[k].to_numpy() for k in ['y','match_cell']+TARGETS+REDUCED}
    result = lf.fit(d,TARGETS,[],REDUCED,'match_cell','match_cell')
    require(result['status']=='ESTIMATED', 'Reduced tenure reference not identified')
    # Independent dense FWL check and HC1 including all absorbed cell effects.
    g = pd.factorize(frame.match_cell.astype(str),sort=True)[0]; G = int(g.max()+1); ng = np.bincount(g)
    y = frame.y.to_numpy(float); X = frame[TARGETS+REDUCED].to_numpy(float)
    y = y - (np.bincount(g,weights=y)/ng)[g]
    X = X - np.column_stack([np.bincount(g,weights=X[:,j])/ng for j in range(X.shape[1])])[g]
    B = np.linalg.inv(X.T@X); beta=B@(X.T@y); e=y-X@beta; n=len(y); df=n-G-X.shape[1]
    influence=(X@B[:,:2])*e[:,None]; V=influence.T@influence*n/df
    require(np.allclose(beta[:2]*100,[result['estimates'][t]['coefficient_pp'] for t in TARGETS],rtol=2e-7,atol=2e-8),'Independent reduced tenure coefficient mismatch')
    return dict(original=result,HC1_covariance_pp2=V*10000,n=n,cells=G,
      estimates=[dict(term=t,coefficient_pp=float(beta[j]*100),HC1_se_pp=float(np.sqrt(V[j,j])*100),cell_CR1_se_pp=result['estimates'][t]['se_pp']) for j,t in enumerate(TARGETS)])

def serialize_fit(fit):
    result=dict(model=fit.model,coefficients=fit.coefficients.to_dict('records'),covariance=fit.covariance.tolist(),kept_names=fit.kept_names,
                contrast=pc.coefficient_difference(fit,'ever_kind_fair_state','ever_kind_clearly_worse_state','competitive_minus_lost'))
    if fit.model['covariance']=='CR1':
        df=fit.model['clusters']-1;critical=stats.t.ppf(.975,df)
        for row in result['coefficients']:
            if row['status']=='estimated':
                row.update(cell_t_df=df,cell_t_ci95_low_pp=row['coefficient_pp']-critical*row['se_pp'],cell_t_ci95_high_pp=row['coefficient_pp']+critical*row['se_pp'],cell_t_p=float(2*stats.t.sf(abs(row['statistic']),df)))
        r=result['contrast'];r.update(cell_t_df=df,cell_t_ci95_low_pp=r['difference_pp']-critical*r['se_pp'],cell_t_ci95_high_pp=r['difference_pp']+critical*r['se_pp'],cell_t_p=float(2*stats.t.sf(abs(r['statistic']),df)))
    return result

def reset_full_panel_fields(frame):
    """Do not accidentally retain pre-pool snapshot behavioral summaries."""
    d=frame.copy()
    for key in ['total_opps','total_kind_count','fair_opps','fair_kind_count','clearly_worse_opps','clearly_worse_kind_count','excluded_middle_opps','excluded_middle_kind_count','active_months','share_tournament','mean_chooser_elo','sd_chooser_elo']:
        d[key]=d['panel_'+key]
    d['ever_kind_fair_state']=(d.fair_kind_count>0).astype(int)
    d['ever_kind_clearly_worse_state']=(d.clearly_worse_kind_count>0).astype(int)
    d['rating_tier']=np.select([d.mean_chooser_elo<1200,d.mean_chooser_elo<1600,d.mean_chooser_elo<2000,d.mean_chooser_elo<2400],['lt1200','1200_1599','1600_1999','2000_2399'],default='2400_plus')
    return d

def tenure_full_models(frame, out):
    require('log_age' in frame and np.isfinite(frame.log_age.to_numpy(float)).all(),
            'D2 requires logged factual baseline account age on every frozen account')
    frame=reset_full_panel_fields(frame)
    # These histories and opportunity counts already define the age-restricted check.
    frame['ever_kind_fair_state']=frame.ever_fair.astype(int); frame['ever_kind_clearly_worse_state']=frame.ever_losing.astype(int)
    frame['fair_opps']=frame.nf;frame['clearly_worse_opps']=frame.nl;frame['total_opps']=frame.nt
    frame['fair_kind_count']=frame.kf;frame['clearly_worse_kind_count']=frame.kl
    prepared,groups,imputation=pm.prepare_features(frame)
    controls=list(dict.fromkeys(['log_fair_opps','log_clearly_worse_opps','log_age']+groups['all']))
    models=[]
    for covariance in ['HC1','CR1']:
        fit=pc.fit_absorbed_ols(prepared,model_name='D2_fixed_age365_full_panel_compositions_'+covariance,y_col='patron_pp',
             regressors=['ever_kind_fair_state','ever_kind_clearly_worse_state']+controls,fe_col='match_cell',covariance=covariance,
             cluster_col='match_cell' if covariance=='CR1' else None,standardize=[x for x in controls if x in groups['standardize']+['log_clearly_worse_opps','log_age']],estimand_class='D2_same_frozen_tenure_accounts_full_Table4B_control_set_plus_logged_baseline_account_age')
        require(fit.model['n']==len(frame),'Full controls silently dropped tenure accounts')
        require(all(t in fit.kept_names for t in ['ever_kind_fair_state','ever_kind_clearly_worse_state']),'Tenure concession indicator not identified')
        require('log_age' in fit.kept_names,'Logged factual baseline account age was not retained in D2 full controls')
        models.append(serialize_fit(fit))
    save(out/'report/D2_FULL_CONTROLS.json',dict(status='COMPUTED',accounts=len(frame),cells=int(frame.match_cell.nunique()),models=models,imputation=imputation,
       timing='Concession histories and competitive/clearly-worse/total opportunity counts use games faced after age365. Other behavioral compositions, rating summaries and activity use the full current certified panel. Full Table4B controls additionally retain log(1+first_age), where first_age is days from factual account creation to the original factual first panel game. This is the same log_age as the reduced tenure specification, alongside Table4B account age at the August query. Profile covariates use the same August snapshot and original Table4B transformations. Original tenure sample cells are retained. Profile missingness imputed within these fixed cells before fitting, with global fallback. This is not an all-post365-compositions specification.',
       covariance='Frozen Table4B HC1/CR1 routine; its small-sample factors use retained-regressor rank, while the separately reproduced old tenure fit includes absorbed cells in its df. Normal intervals are preserved; CR1 additionally reports t intervals with cells-1 df.',
       all_post365_compositions='NOT_RUN; do not describe full-panel composition controls as post365 controls.'))
    return models

def d2(c, paths, auth, args, out):
    accounts=args.project/'output/tenure_responsibility_v100/c539ba215e708b22/PRIVATE/accounts.parquet'
    require(accounts.is_file() and sha(accounts)==ACCOUNT_SHA,'Frozen factual tenure age anchors unavailable or changed')
    c.execute('CREATE OR REPLACE TEMP VIEW historical_accounts AS SELECT * FROM '+pq(accounts))
    c.execute('''CREATE OR REPLACE TEMP TABLE ages AS SELECT lower(trim(username_norm)) username_norm,match_cell,
      coalesce(try_cast(json_extract_string(try_cast(raw_user_json AS JSON),'$.createdAt') AS BIGINT),try_cast(created_at_ms AS BIGINT)) created_ms,
      CASE WHEN returned AND NOT coalesce(try_cast(json_extract_string(try_cast(raw_user_json AS JSON),'$.disabled') AS BOOLEAN),FALSE)
        THEN coalesce(try_cast(json_extract_string(try_cast(raw_user_json AS JSON),'$.patron') AS BOOLEAN),FALSE)::INTEGER END y
      FROM snapshot''')
    require(c.execute("SELECT count(*) FROM snapshot WHERE returned AND coalesce(json_type(try_cast(raw_user_json AS JSON))<>'OBJECT',true)").fetchone()[0]==0,'Malformed August raw profile')
    require(c.execute("SELECT count(*) FROM snapshot WHERE created_at_ms IS NOT NULL AND try_cast(json_extract_string(try_cast(raw_user_json AS JSON),'$.createdAt') AS BIGINT) IS NOT NULL AND created_at_ms<>try_cast(json_extract_string(try_cast(raw_user_json AS JSON),'$.createdAt') AS BIGINT)").fetchone()[0]==0,'Raw/normalized creation dates disagree')
    c.execute('''CREATE OR REPLACE TEMP TABLE tenure_accounts AS SELECT a.chooser,any_value(a.username) username_norm,
      any_value(p.y)::INTEGER y,any_value(p.match_cell) match_cell,
      (any_value(a.first_ms)-any_value(p.created_ms))/86400000. first_age,
      avg(s.chooser_elo)/100. rating100,count(*) nt,
      count(*) FILTER(WHERE s.engine_eval_cp_disconnected>=-100) nf,
      count(*) FILTER(WHERE s.engine_eval_cp_disconnected<=-300) nl,
      coalesce(sum(s.outcome_kind_draw) FILTER(WHERE s.engine_eval_cp_disconnected>=-100),0) kf,
      coalesce(sum(s.outcome_kind_draw) FILTER(WHERE s.engine_eval_cp_disconnected<=-300),0) kl
      FROM src s JOIN historical_accounts a ON s.chooser_user_id=a.chooser JOIN ages p ON a.username=p.username_norm
      WHERE p.y IS NOT NULL AND p.created_ms BETWEEN 946684800000 AND epoch_ms(current_timestamp)
        AND a.first_ms>=p.created_ms AND (s.api_created_at_ms-p.created_ms)/86400000.>=365
      GROUP BY a.chooser HAVING nf>=4 AND nl>=4 AND any_value(p.match_cell) IS NOT NULL''')
    c.execute('''CREATE OR REPLACE TEMP VIEW tenure AS SELECT *, (kf>0)::INTEGER ever_fair,(kl>0)::INTEGER ever_losing,
      ln(1+nf) log_nf,ln(1+nl) log_nl,ln(1+first_age) log_age FROM tenure_accounts''')
    frame=c.execute('SELECT * FROM tenure ORDER BY chooser').fetchdf()
    require(len(frame)==TENURE_ACCOUNTS and frame.chooser.nunique()==TENURE_ACCOUNTS and frame.match_cell.nunique()==TENURE_CELLS,'D2 fixed tenure cohort changed')
    baseline=baseline_fit(frame);reference=load(VENDOR/'tenure_reference.json')
    for got, ref in zip(baseline['estimates'], reference['estimates']):
        require(got['term']==ref['term'],'Reference term ordering differs')
        for col in ['coefficient_pp','HC1_se_pp','cell_CR1_se_pp']:
            require(np.isclose(got[col],ref[col],rtol=2e-7,atol=2e-8),'D2 reduced reference fails: '+col)
    ids_sha=hashlib.sha256(frame.chooser.to_numpy(dtype='<i8').tobytes()).hexdigest()
    save(out/'report/D2_REDUCED_REPLAY.json',dict(status='REPRODUCED',**baseline,
       sorted_chooser_ids_sha256=ids_sha,original_match_cells_retained=True,
       cohort_rule='Current main opportunities faced after age365; original factual first_ms and original August match_cell; active returned August profiles with valid factual creation dates; at least4 competitive and4 clearly-worse opportunities.'))
    copy(c,'SELECT * FROM tenure ORDER BY chooser',out/'PRIVATE/D2_FIXED_TENURE.parquet')
    # The snapshot supplies only immutable design/profile fields. build_cache
    # recomputes all full-panel game summaries on authenticated current inputs.
    bridge=out/'PRIVATE/D2_SNAPSHOT_BRIDGE.parquet'
    copy(c,'SELECT s.* FROM snapshot s SEMI JOIN tenure t USING(username_norm)',bridge)
    require(c.execute('SELECT count(*) FROM '+pq(bridge)).fetchone()[0]==len(frame),'Full-profile join changed fixed tenure identities')
    paneldir=out/'PRIVATE/exact_panel_inputs';paneldir.mkdir(parents=True,exist_ok=True)
    for r in auth['panels']:
        target=paneldir/('month='+r['month'])/'analysis_panel.parquet';target.parent.mkdir(parents=True,exist_ok=True)
        if target.is_symlink():require(target.resolve()==Path(r['path']).resolve(),'D2 cached panel binding changed')
        else:require(not target.exists(),'Unexpected D2 panel copy');target.symlink_to(Path(r['path']).resolve())
    features=out/'PRIVATE/D2_FULL_PANEL_FEATURES.parquet'
    cb.build_cache(c,dict(snapshot=bridge,stage07_glob=paneldir/'month=*/analysis_panel.parquet'),features)
    feature_frame=c.execute('''SELECT f.*,t.y::INTEGER patron,t.y,t.chooser,t.nt,t.nf,t.nl,t.kf,t.kl,t.ever_fair,t.ever_losing,t.log_age
      FROM '''+pq(features)+''' f JOIN tenure t USING(username_norm) ORDER BY t.chooser''').fetchdf()
    require(len(feature_frame)==len(frame) and np.array_equal(feature_frame.chooser,frame.chooser),'Full-control feature join changed cohort')
    require(feature_frame.match_cell.equals(frame.match_cell),'Original tenure cells changed')
    require(feature_frame.panel_total_opps.notna().all(),'Missing current-panel feature histories')
    tenure_full_models(feature_frame,out)
    require(sha(accounts)==ACCOUNT_SHA,'Factual age anchor changed during run')

def run_family(args, auth, out):
    out=Path(out);(out/'PRIVATE').mkdir(parents=True,exist_ok=True);(out/'report').mkdir(parents=True,exist_ok=True)
    # A failed new attempt must not export a previous attempt's estimates.
    for pattern in ['D1_*.json','D1_*.csv','D2_*.json','D3_*.json','D3_*.csv','D_STATUS.json']:
        for old in (out/'report').glob(pattern):old.unlink()
    paths=authenticate_badges(args,out)
    c=duckdb.connect();c.execute('SET threads='+str(min(args.workers,4)));c.execute('SET memory_limit='+q(str(args.memory_gb)+'GiB'))
    c.execute('SET temp_directory='+q(out/'PRIVATE/spill'));c.execute('SET preserve_insertion_order=false')
    states={}
    try:
        c.execute('CREATE TEMP VIEW src AS SELECT * FROM '+pq([r['path'] for r in auth['panels']]))
        c.execute('''CREATE TEMP TABLE domain AS SELECT chooser_user_id::BIGINT chooser,any_value(lower(trim(chooser_username_norm))) username_norm,
          count(DISTINCT lower(trim(chooser_username_norm))) AS username_count FROM src GROUP BY chooser_user_id''')
        require(c.execute('SELECT count(*),count(DISTINCT username_norm),max(username_count) FROM domain').fetchone()==(MAIN_CHOOSERS,MAIN_CHOOSERS,1),'Current chooser domain not one-to-one or wrong census')
        d1(c,paths,out);states['D1']='COMPUTED'
        for table in ['population_badges','ranked','domain']:c.execute('DROP TABLE '+table)
        try:d2(c,paths,auth,args,out);states['D2']='COMPUTED'
        except Exception as exc:
            states['D2']='BLOCKED';save(out/'report/D2_BLOCKED.json',dict(status='BLOCKED',reason=str(exc),no_substitute_estimates=True));raise
    finally:
        c.close();save(out/'report/D_STATUS.json',states)
    for name,path in paths.items():
        ref=next(r for r in load(out/'PRIVATE/BADGE_INPUTS.json') if r['role']==name)
        require(path.stat().st_size==ref['bytes'] and sha(path)==ref['sha256'],'Badge input changed during computation: '+name)
    return dict(status='COMPLETE',items=states,new_profile_queries=0,private_rows_exported=False)

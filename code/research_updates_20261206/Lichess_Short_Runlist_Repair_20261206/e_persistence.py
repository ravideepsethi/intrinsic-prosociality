"""E1: full-cohort persistence after leave-one-account-out condition adjustment.

One narrow scan of the authenticated main panel forms account/cell sufficient
statistics. All later work uses those statistics, not repeated panel scans.
"""
from pathlib import Path
import csv
import hashlib
import json
import math
import os
import time

VERSION = 'e1_full_cohort_v1'
MAIN_N = 41513719
MAIN_K = 570422
REFERENCE = dict(accounts=665720, opportunities=10058104, concessions=245534,
                 prior_conceders=62563, no_prior_conceders=603157,
                 raw_equal=0.5457730065650469,
                 raw_total_opportunity_weighted=0.618138586800194)
PARENT_MATERIAL = 'aa7e95f275c18f43d9ad95af523b9b0d769704ddebf4aea4d3655a2e1b07ef5d'
PERSISTENCE_PARENT = '2843954ece49b1447ceb314e1dae06160f3471ce173700efe0ea6ee719b467db'


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def qs(value):
    return "'" + str(value).replace("'", "''") + "'"


def save(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.partial')
    temp.write_text(json.dumps(value, indent=2, allow_nan=False) + '\n')
    os.replace(temp, path)


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as handle:
        for data in iter(lambda: handle.read(4 * 1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def make_cells(db, source_sql, authors=()):
    """Source columns: chooser, recipient, y, board, ply, month, speed.

    Noncompetitive rows are retained in one audit bucket. Competitive rows are
    aggregated at the account/cell level, permitting exact whole-account leaveout.
    """
    author_values = ','.join(str(int(x)) for x in authors)
    author_check = ('chooser IN (' + author_values + ') OR recipient IN (' + author_values + ')') if authors else 'false'
    db.execute(f'''CREATE OR REPLACE TEMP TABLE e1_all_cells AS
      WITH raw AS ({source_sql}), checked AS (
        SELECT *,coalesce(board>=-100,false) competitive,
          (chooser IS NULL OR recipient IS NULL OR chooser=recipient OR y IS NULL OR y NOT IN (0,1)
           OR board IS NULL OR NOT isfinite(board) OR ply IS NULL OR ply<0
           OR speed IS NULL OR trim(speed)='' OR month IS NULL
           OR month NOT IN ('2023-11','2023-12','2024-01','2024-02','2024-03','2024-04','2024-05',
            '2024-06','2024-07','2024-08','2024-09','2024-10','2024-11','2024-12','2025-01','2025-02',
            '2025-03','2025-04','2025-05','2025-06','2025-07','2025-08','2025-09','2025-10')) invalid,
          ({author_check}) author_hit FROM raw
      ), projected AS (
        SELECT competitive,CASE WHEN competitive THEN chooser END chooser,
          CASE WHEN competitive THEN CASE WHEN month<'2024-11' THEN 1 ELSE 2 END END yr,
          CASE WHEN competitive THEN CASE WHEN board<=100 THEN 2 WHEN board<300 THEN 3 ELSE 4 END END pos_bin,
          CASE WHEN competitive THEN CASE WHEN ply<=4 THEN 0 WHEN ply<=6 THEN 1 WHEN ply<=8 THEN 2
            WHEN ply<=10 THEN 3 WHEN ply<=20 THEN 4 WHEN ply<=40 THEN 5 WHEN ply<=80 THEN 6 ELSE 7 END END stage,
          CASE WHEN competitive THEN speed END speed,y,invalid,author_hit,ply FROM checked
      )
      SELECT competitive,chooser,yr,pos_bin,stage,speed,count(*)::BIGINT n,sum(y)::BIGINT k,
        sum(invalid::BIGINT)::BIGINT invalid_rows,sum(author_hit::BIGINT)::BIGINT author_rows,
        sum((ply<2)::BIGINT)::BIGINT below_two_plies
      FROM projected GROUP BY competitive,chooser,yr,pos_bin,stage,speed''')


def compute(db, out, expected=None, main_expected=None):
    """Compute point correlations; account identifiers stay under PRIVATE/."""
    out = Path(out)
    (out / 'report').mkdir(parents=True, exist_ok=True)
    (out / 'PRIVATE').mkdir(parents=True, exist_ok=True)
    totals = db.execute('''SELECT sum(n),sum(k),sum(invalid_rows),sum(author_rows),
      sum(n) FILTER(WHERE competitive),sum(k) FILTER(WHERE competitive),
      count(*) FILTER(WHERE competitive),sum(below_two_plies) FROM e1_all_cells''').fetchone()
    main_n, main_k, invalid, author_hits, comp_n, comp_k, cell_n, early_n = map(int, totals)
    save(out / 'report/INPUT_AUDIT.json', dict(main_opportunities=main_n, main_concessions=main_k,
         invalid_rows=invalid, author_rows=author_hits, opportunities_below_two_plies=early_n))
    require(invalid == 0, 'E1: invalid source rows; no missing cell variables may be silently dropped.')
    require(author_hits == 0, 'E1: author present in authenticated main input.')
    if main_expected is not None:
        require((main_n, main_k) == tuple(main_expected), 'E1: main-panel counts differ from the certified panel.')
        require(early_n == 0, 'E1: observed 0/1-ply games; the stage label 2-4 needs review. Literal ply<=4 binning is unchanged.')
    db.execute('''CREATE OR REPLACE TEMP TABLE e1_years AS
      SELECT chooser,yr,sum(n)::BIGINT n,sum(k)::BIGINT k FROM e1_all_cells WHERE competitive GROUP BY chooser,yr''')
    db.execute('''CREATE OR REPLACE TEMP TABLE e1_cohort AS
      SELECT a.chooser,a.n n1,a.k k1,b.n n2,b.k k2
      FROM e1_years a JOIN e1_years b ON a.chooser=b.chooser AND b.yr=2
      WHERE a.yr=1 AND a.n>=1 AND b.n>=1 AND a.n+b.n>=4''')
    cohort = db.execute('''SELECT count(*),sum(n1+n2),sum(k1+k2),
      count(*) FILTER(WHERE k1>0),count(*) FILTER(WHERE k1=0) FROM e1_cohort''').fetchone()
    keys = ['accounts', 'opportunities', 'concessions', 'prior_conceders', 'no_prior_conceders']
    counts = dict(zip(keys, map(int, cohort)))
    save(out / 'report/COHORT_AUDIT.json', dict(observed=counts, expected=expected))
    require(counts['accounts'] >= 2, 'E1: fewer than two eligible accounts.')
    if expected is not None:
        for key in keys:
            require(counts[key] == expected[key], 'E1: cohort gate failed for ' + key)
    # The reference universe is all main-panel competitive opportunities, not
    # only returning cohort members. Account/cell totals remove every own row.
    db.execute('''CREATE OR REPLACE TEMP TABLE e1_cell_totals AS
      SELECT yr,pos_bin,stage,speed,sum(n)::BIGINT nt,sum(k)::BIGINT kt,count(*) accounts
      FROM e1_all_cells WHERE competitive GROUP BY yr,pos_bin,stage,speed''')
    unsupported = db.execute('''SELECT count(*),coalesce(sum(c.n),0),count(DISTINCT c.chooser)
      FROM e1_all_cells c JOIN e1_cohort q USING(chooser)
      JOIN e1_cell_totals t USING(yr,pos_bin,stage,speed)
      WHERE c.competitive AND t.nt<=c.n''').fetchone()
    support = dict(unsupported_account_cells=int(unsupported[0]), unsupported_opportunities=int(unsupported[1]),
                   affected_cohort_accounts=int(unsupported[2]),
                   policy='Stop without an adjusted estimate if a cohort account/cell has no other-account reference.')
    save(out / 'report/CELL_SUPPORT.json', support)
    require(unsupported[0] == 0, 'E1: a cohort condition cell has no other account; see CELL_SUPPORT.json. No cohort was silently changed.')
    db.execute('''CREATE OR REPLACE TEMP TABLE e1_residual_years AS
      SELECT c.chooser,c.yr,sum(c.n)::BIGINT n,
        sum(c.k-c.n*((t.kt-c.k)::DOUBLE/(t.nt-c.n)))/sum(c.n) adjusted_rate
      FROM e1_all_cells c JOIN e1_cohort q USING(chooser)
      JOIN e1_cell_totals t USING(yr,pos_bin,stage,speed)
      WHERE c.competitive GROUP BY c.chooser,c.yr''')
    db.execute('''CREATE OR REPLACE TEMP TABLE e1_rates AS
      SELECT q.*,q.k1::DOUBLE/q.n1 raw1,q.k2::DOUBLE/q.n2 raw2,
        r1.adjusted_rate adjusted1,r2.adjusted_rate adjusted2,q.n1+q.n2 w
      FROM e1_cohort q JOIN e1_residual_years r1 ON q.chooser=r1.chooser AND r1.yr=1 AND q.n1=r1.n
      JOIN e1_residual_years r2 ON q.chooser=r2.chooser AND r2.yr=2 AND q.n2=r2.n''')
    complete = db.execute('''SELECT count(*),count(*) FILTER(WHERE NOT isfinite(raw1) OR NOT isfinite(raw2)
      OR NOT isfinite(adjusted1) OR NOT isfinite(adjusted2)) FROM e1_rates''').fetchone()
    require(complete == (counts['accounts'], 0), 'E1: raw and adjusted cohorts/counts disagree.')
    raw, adjusted = db.execute('SELECT corr(raw1,raw2),corr(adjusted1,adjusted2) FROM e1_rates').fetchone()
    def weighted(x, y):
        # Centered two-pass moments avoid subtracting two large, close raw sums.
        query = f'''WITH means AS (SELECT sum(w*{x})/sum(w) mx,sum(w*{y})/sum(w) my FROM e1_rates)
          SELECT sum(w*({x}-mx)*({y}-my))/sqrt(sum(w*pow({x}-mx,2))*sum(w*pow({y}-my,2)))
          FROM e1_rates CROSS JOIN means'''
        return db.execute(query).fetchone()[0]
    weighted_raw = weighted('raw1', 'raw2')
    weighted_adjusted = weighted('adjusted1', 'adjusted2')
    require(all(x is not None and math.isfinite(x) for x in (raw, adjusted, weighted_raw, weighted_adjusted)),
            'E1: a correlation is undefined; inspect rate variation.')
    if expected is not None:
        require(math.isclose(raw, expected['raw_equal'], rel_tol=0, abs_tol=1e-10), 'E1: unadjusted equal-account correlation does not reproduce.')
        require(math.isclose(weighted_raw, expected['raw_total_opportunity_weighted'], rel_tol=0, abs_tol=1e-10),
                'E1: total-opportunity-weighted correlation does not reproduce.')
    rows = [dict(weighting='equal_accounts', unadjusted=raw, adjusted=adjusted,
                 adjusted_minus_unadjusted=adjusted-raw, accounts=counts['accounts']),
            dict(weighting='total_competitive_opportunities_n1_plus_n2', unadjusted=weighted_raw,
                 adjusted=weighted_adjusted, adjusted_minus_unadjusted=weighted_adjusted-weighted_raw, accounts=counts['accounts'])]
    with (out / 'report/E1_PERSISTENCE.csv').open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    db.execute(f'''COPY (SELECT * FROM e1_rates ORDER BY chooser) TO {qs(out / 'PRIVATE/account_rates.parquet')}
      (FORMAT PARQUET,COMPRESSION ZSTD)''')
    result = dict(status='E1_FULL_COHORT_POINT_ESTIMATES_COMPLETE', cohort=counts, estimates=rows,
                  main_opportunities=main_n, main_concessions=main_k,
                  reference_competitive_opportunities=comp_n, reference_competitive_concessions=comp_k,
                  reference_account_cells=cell_n, point_estimates_only=True,
                  account_identifiers_in_share_reports=False, api_requests=0, engine_evaluations=0,
                  raw_baseline_reproduced=(expected is not None), cell_support=support)
    save(out / 'report/RESULTS.json', result)
    return result


def run_family(args, auth, out):
    import duckdb
    require(duckdb.__version__ == '1.3.2', 'E1 requires the primary pinned DuckDB 1.3.2 environment.')
    out = Path(out); (out/'PRIVATE').mkdir(parents=True, exist_ok=True); (out/'report').mkdir(exist_ok=True)
    # A failed refreshed run must not leave an older estimate looking current.
    for name in ('RESULTS.json', 'E1_PERSISTENCE.csv', 'METHOD.json', 'FAILURE.json'):
        (out/'report'/name).unlink(missing_ok=True)
    started = time.monotonic()
    panels = auth['panels']
    require(len(panels) == 24 and sum(int(x['rows']) for x in panels) == MAIN_N, 'E1: certified panel coverage differs.')
    require(len(auth['authors']) == 2, 'E1: author exclusion binding differs.')
    identity = dict(version=VERSION, code_sha256=sha(__file__),
                    inputs=[{k:r[k] for k in ('path','sha256','bytes','rows','month')} for r in panels],
                    authors=list(map(int, auth['authors'])))
    config = hashlib.sha256(json.dumps(identity, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    cells = out/'PRIVATE/account_cells.parquet'; receipt = out/'PRIVATE/ACCOUNT_CELLS.json'
    db = duckdb.connect()
    db.execute(f'SET threads={max(1, min(10, int(args.workers)))}')
    db.execute('SET preserve_insertion_order=false')
    db.execute('SET memory_limit=' + qs(str(max(1., float(args.memory_gb)-2.))+'GiB'))
    spill = out/'PRIVATE/spill'; spill.mkdir(exist_ok=True)
    db.execute('SET temp_directory=' + qs(spill))
    try:
        reused = False
        if cells.exists() and receipt.exists():
            old = json.loads(receipt.read_text())
            reused = old.get('config_sha256') == config and old.get('bytes') == cells.stat().st_size and old.get('sha256') == sha(cells)
        if reused:
            print('E1: reusing verified account/cell sufficient statistics.', flush=True)
            db.execute('CREATE TEMP VIEW e1_all_cells AS SELECT * FROM read_parquet(' + qs(cells) + ')')
        else:
            print('E1: scanning the 24 authenticated panels once for account/cell totals.', flush=True)
            paths = '[' + ','.join(qs(r['path']) for r in panels) + ']'
            source = f'''SELECT chooser_user_id::BIGINT chooser,disconnected_user_id::BIGINT recipient,
              outcome_kind_draw::INTEGER y,engine_eval_cp_disconnected::DOUBLE board,ply_count::BIGINT ply,
              month::VARCHAR AS "month",api_speed::VARCHAR speed FROM read_parquet({paths},hive_partitioning=false)'''
            make_cells(db, source, auth['authors'])
            part = cells.with_suffix('.partial.parquet')
            db.execute(f'COPY e1_all_cells TO {qs(part)} (FORMAT PARQUET,COMPRESSION ZSTD)')
            os.replace(part, cells)
            save(receipt, dict(config_sha256=config, bytes=cells.stat().st_size, sha256=sha(cells)))
        aggregation_seconds = time.monotonic()-started
        result = compute(db, out, expected=REFERENCE, main_expected=(MAIN_N, MAIN_K))
        result.update(seconds_this_launch=time.monotonic()-started, aggregation_seconds=aggregation_seconds,
                      sufficient_statistics_reused=reused)
        save(out/'report/RESULTS.json', result)
        save(out/'report/METHOD.json', dict(
            cohort='At least one competitive opportunity in each year and at least four total; includes never-conceders.',
            periods=['2023-11 through 2024-10','2024-11 through 2025-10'],
            conditioning_cells='Year by five-bin position category by eight-stage category by speed. Only the three competitive position categories enter E1.',
            stage_labels=['2-4','5-6','7-8','9-10','11-20','21-40','41-80','81+'],
            original_stage_rule='The first stage uses ply<=4, exactly as the original producer; current eligible pool games have no 0- or 1-ply observations.',
            reference='All competitive main-panel opportunities, including players outside the returning cohort.',
            adjustment='For each account/cell remove ALL of that account\'s opportunities and concessions from the reference. Subtract the resulting other-account cell rate from each own outcome, then average residuals by account/year.',
            weights='Primary: equal accounts. Companion: n1+n2 competitive opportunities, matching Table 3A.',
            unsupported_cells='No adjusted result is produced if any cohort account/cell has no other-account reference.',
            rate_clipping=False, game_conditions_adjustment='Descriptive adjustment; not a causal model or unique identification of stable traits.',
            uncertainty='Requested point correlations only. The old bootstrap SE is not reused for the new adjusted correlation.',
            frozen_material_parent=PARENT_MATERIAL, raw_persistence_parent=PERSISTENCE_PARENT,
            private_data_rerun=True, new_engine_work=False,
            runtime='One narrow panel scan and account/cell aggregations; authenticated cell checkpoints are reused. No 1,999-resample bootstrap.'))
        return result
    except Exception as exc:
        save(out/'report/FAILURE.json', dict(status='E1_FAILED_NO_CURRENT_ESTIMATE',
             error_type=type(exc).__name__, error=str(exc), seconds_this_launch=time.monotonic()-started))
        for name in ('RESULTS.json', 'E1_PERSISTENCE.csv', 'METHOD.json'):
            (out/'report'/name).unlink(missing_ok=True)
        raise
    finally:
        db.close()

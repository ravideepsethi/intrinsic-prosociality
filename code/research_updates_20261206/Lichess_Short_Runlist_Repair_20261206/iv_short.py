"""Only retained short-list IV checks; unchanged fits reuse exact v1 receipts."""
from pathlib import Path
import csv
import importlib
import os
import sys

from a_additions import (load_frozen, original_identity, validated_result,
                        validate_primary_result, environment_share, common_balance_units)

OLS_AUTHORITY_SHA = '09e786bd5a095f71178d4ca4f4488dde132fc8821381592fd08cc0d93ddd2330'
PRIMARY_WHERE = 'q.uniform_keep'
TERMS = ['first_stage', 'rf_y', 'iv_y']


def verified_file(path, conf, b):
    path = Path(path)
    receipt = path.parent / '_DONE.json'
    if not path.is_file() or not receipt.is_file():
        return False
    rec = b.read(receipt)
    b.require(rec.get('config_sha256') == conf, 'Checkpoint configuration differs: ' + str(path))
    rows = [r for r in rec.get('files', []) if r['path'] == path.name]
    b.require(len(rows) == 1, 'Checkpoint does not bind file: ' + str(path))
    b.require(path.stat().st_size == rows[0]['bytes'] and b.sha(path) == rows[0]['sha256'],
              'Checkpoint checksum differs: ' + str(path))
    return True


class Fits:
    def __init__(self, args, auth, out):
        self.args, self.auth, self.out = args, auth, Path(out)
        self.base = load_frozen(args.primary_package)
        self.b, self.m, self.models = self.base.b, self.base.m, self.base.models
        import duckdb
        self.b.require(duckdb.__version__ == '1.3.2', 'Use the pinned DuckDB 1.3.2 launcher')
        for name, value in [('UNIFORM90_WORKERS', min(args.workers, 10)),
                            ('UNIFORM90_FE_THREADS', min(args.workers, 4)),
                            ('UNIFORM90_MEMORY_GIB', args.memory_gb)]:
            os.environ[name] = str(value)
        sys.path.insert(0, str(self.base.ROOT))
        self.old_modules = importlib.import_module('modules_primary')
        self.old_optional = importlib.import_module('optional_primary')
        self.old_identity = original_identity(self.base, auth)
        self.old_conf = self.b.c.key(self.old_identity)
        self.old_run = Path(args.project) / 'derived/replication/primary_companions_v100_PRIVATE' / self.old_conf[:16]
        if (self.old_run / 'config.json').exists():
            self.b.require(self.b.read(self.old_run / 'config.json') == self.old_identity, 'Original companion identity differs')
        self.identity = dict(version='short_IV_1.0.0', original_config_sha256=self.old_conf,
                             module_sha256=self.b.sha(__file__),
                             position_split='[-100,100) versus [100,infinity); separate primary fits; no stakes')
        self.conf = self.b.c.key(self.identity)
        self.b.save(self.out / 'config.json', self.identity)
        self.source, self.scores = Path(auth['source']), Path(auth['scores'])
        self.results, self.origins = {}, {}
        self.primary_source = self.primary_scores = None

    def cached(self, label, need_influence=True):
        # Every old label below has exactly its original sample/control/score definition.
        path = self.old_run / 'PRIVATE/models' / label / 'result.json'
        result = validated_result(path, self.old_conf, self.b)
        if result is None:
            return None
        if need_influence and not verified_file(path.parent / 'influence_PRIVATE.parquet', self.old_conf, self.b):
            return None
        for row in result['estimates']:
            self.b.require(row['sample'] == label and row['history'] == 'uniform90_gap0'
                and row['covariance'] == 'shared_account_OR_exposure_date_CR0'
                and abs(row['score_sd'] - self.m.SD) < 1e-14, 'Nonprimary cached model: ' + label)
        self.results[label] = result
        self.origins[label] = 'VALIDATED_ORIGINAL_COMPANIONS_CHECKPOINT'
        return dict(name=label, output=str(path.parent))

    def fit(self, label, where=PRIMARY_WHERE, score='A', level='X0_ENV_indicator',
            balance=False, first_stage_only=False, source=None, scores=None, reuse=True):
        if reuse:
            cached = self.cached(label, need_influence=not (balance or first_stage_only))
            if cached is not None:
                return cached
        source = Path(source) if source is not None else self.source
        scores = Path(scores) if scores is not None else self.scores
        src, sc = self.models.sample(self.args, self.out, self.conf, source, scores, label, where, score, legacy=False)
        self.b.require(self.b.rows(src) >= 2000, 'Unsupported requested model with fewer than 2,000 rows: ' + label)
        job = self.m.job_for(self.out, self.conf, label, src, sc, legacy=False, balance=balance)
        job['level'] = level
        # Target columns project independently. New balance jobs need only the
        # eight traits; old cached jobs may also contain unused outcome fits.
        if balance:
            job.update(outcomes=[], iv=False)
        elif first_stage_only:
            job.update(outcomes=['received'], iv=False)
        with self.b.heartbeat('Short-list IV model ' + label):
            self.m.fit(job)
        self.results[label] = self.b.read(Path(job['output']) / 'result.json')
        self.origins[label] = 'SHORT_LIST_CHECKPOINT'
        return job

    def contrast(self, left, right, label, old_label=None):
        rows = None
        if old_label and all(self.origins[j['name']] == 'VALIDATED_ORIGINAL_COMPANIONS_CHECKPOINT' for j in (left, right)):
            rows = validated_result(self.old_run / 'PRIVATE/contrasts' / old_label / 'result.json', self.old_conf, self.b)
        if rows is None:
            rows = self.m.contrast(self.out, self.conf, left, right, label, TERMS)
        return rows

    def primary(self):
        # Share this authenticated selection with the interval module, without refitting IV there.
        self.primary_source, self.primary_scores = self.models.sample(
            self.args, self.out, self.conf, self.source, self.scores, 'primary_main', PRIMARY_WHERE, legacy=False)
        ids = self.m.frozen.col(self.primary_source, 'row_id')
        self.b.require(len(ids) == self.base.PRIMARY_N and self.m.frozen.r.design.row_digest(ids) == self.base.PRIMARY_IDS,
                       'Primary exposure row identities differ')
        self.b.require(self.m.np.array_equal(ids, self.m.frozen.col(self.primary_scores, 'row_id')), 'Primary score order differs')
        for field in ('recipient_id', 'opponent_id'):
            self.b.require(not self.m.np.isin(self.m.frozen.col(self.primary_source, field), self.auth['authors']).any(),
                           'Author present in primary exposure frame')
        job = self.cached('primary_main')
        if job is None:
            job = self.m.job_for(self.out, self.conf, 'primary_main', self.primary_source, self.primary_scores, legacy=False)
            with self.b.heartbeat('Primary IV and covariance replay gate'):
                self.m.fit(job)
            self.results['primary_main'] = self.b.read(Path(job['output']) / 'result.json')
            self.origins['primary_main'] = 'SHORT_LIST_CHECKPOINT'
        validate_primary_result(self.base, self.results['primary_main'])
        metadata = self.results['primary_main']['estimates'][0]
        self.b.require(metadata['recipients'] == 1877413, 'Primary recipient count differs')
        frame = dict(status='PASSED', source=str(self.primary_source), scores=str(self.primary_scores),
                     config_sha256=self.conf, rows=len(ids), recipients=metadata['recipients'],
                     row_set_sha256=self.base.PRIMARY_IDS, source_sha256=self.b.sha(self.primary_source),
                     scores_sha256=self.b.sha(self.primary_scores), history='uniform90_gap0',
                     score_unit=self.m.SD, covariance='shared_account_OR_exposure_date_CR0',
                     replay_origin=self.origins['primary_main'], original_config_sha256=self.old_conf)
        self.b.save(self.out / 'report/PRIMARY_FRAME.json', frame)
        self.b.save(self.out / 'report/PRIMARY_REPLAY.json', dict(frame, estimates=self.results['primary_main']['estimates']))
        return job

    def export(self):
        estimates, balances = [], []
        for label, result in self.results.items():
            for row in result['estimates']:
                if result.get('joint_balance') and not row['term'].startswith('balance_'):
                    continue
                row = dict(row, checkpoint_origin=self.origins[label])
                if row['term'].startswith('balance_'):
                    row = common_balance_units(row, self.m.SD)
                estimates.append(row)
            balances.extend(dict(row, checkpoint_origin=self.origins[label]) for row in result.get('joint_balance', []))
        self.b.c.csv_out(self.out / 'report/IV_MODEL_ESTIMATES.csv', estimates)
        self.b.c.csv_out(self.out / 'report/IV_BALANCE_JOINT.csv', balances)


def rows_for(fits, labels):
    return [dict(row, checkpoint_origin=fits.origins[label]) for label in labels for row in fits.results[label]['estimates']]


def environment_runs(fits, primary):
    noenv = fits.fit('primary_without_environment', level='X0')
    for label, level in [('primary_balance_with_environment', 'X0_ENV_indicator'),
                         ('primary_balance_without_environment', 'X0')]:
        fits.fit(label, level=level, balance=True)
        result = fits.results[label]
        fits.b.require(len(result['joint_balance']) == 1 and len(result['joint_balance'][0]['traits']) == 8,
                       'Eight immediate-90-day traits missing')
    contrast = fits.contrast(primary, noenv, 'short_environment_with_minus_without', 'primary_environment_with_minus_without')
    fits.b.c.csv_out(fits.out / 'report/RUN4_ENVIRONMENT_COMPARISON.csv',
                    rows_for(fits, ['primary_main', 'primary_without_environment']))
    fits.b.c.csv_out(fits.out / 'report/RUN4_ENVIRONMENT_CONTRASTS.csv', contrast)


def earlier_runs(fits):
    where = PRIMARY_WHERE + ' AND s.n_B>=5 AND isfinite(s.adjusted_B) AND isfinite(s.expected_B)'
    before = fits.fit('primary_before_only', where, score='B')
    alltime = fits.fit('primary_alltime_before_supported', where)
    same = [fits.results[j['name']]['estimates'][0] for j in (before, alltime)]
    fits.b.require(same[0]['row_set_sha256'] == same[1]['row_set_sha256'], 'Earlier/all-time comparison rows differ')
    contrast = fits.contrast(alltime, before, 'short_alltime_minus_before', 'primary_alltime_minus_before')
    fits.b.c.csv_out(fits.out / 'report/RUN5_EARLIER_SCORE.csv', rows_for(fits, [before['name'], alltime['name']]))
    fits.b.c.csv_out(fits.out / 'report/RUN5_EARLIER_SCORE_CONTRASTS.csv', contrast)


def material_run(fits):
    label = 'primary_material_strict_lt4'
    job = fits.cached(label, need_influence=False)
    if job is None:
        fits.args.material_panels = fits.auth['panels']
        src, sc = fits.old_modules.prepare_material(fits.args, fits.out, fits.conf, fits.primary_source, fits.primary_scores)
        fits.fit(label, source=src, scores=sc, reuse=False)
    fits.b.c.csv_out(fits.out / 'report/RUN6_MATERIAL_LT4.csv', rows_for(fits, [label]))


def subgroup_runs(fits):
    results, counts = [], []
    db = fits.b.connect(fits.out / 'PRIVATE/subgroup_raw_counts', fits.args.memory_gb - 2)
    try:
        fits.b.view(db, 'q', fits.source)
        fits.b.view(db, 's', fits.scores)
        specifications = fits.old_modules.subgroup_specs()
        aggregates = []
        for _, _, condition in specifications:
            filt = ' FILTER (WHERE ' + condition + ')'
            aggregates.extend(['count(*)' + filt,
                '(covar_pop(s.adjusted_A,q.received::DOUBLE)' + filt + ')/(var_pop(s.adjusted_A)' + filt + ')',
                'sum(q.received)' + filt])
        # All 35 candidate subgroups share one read/join; only missing fitted
        # subgroup models subsequently require their own estimation subset.
        raw_stats = db.execute('SELECT ' + ','.join(aggregates) +
                    ' FROM q JOIN s USING(row_id) WHERE ' + PRIMARY_WHERE).fetchone()
    finally:
        db.close()
    # Release the raw join's memory before allocating any regression buffer.
    for index, (family, tag, condition) in enumerate(specifications):
        where = PRIMARY_WHERE + ' AND (' + condition + ')'
        n, raw, receipts = raw_stats[3*index:3*index+3]
        counts.append(dict(family=family, subgroup=tag, n=n, receipts=int(receipts or 0),
                           status='SUPPORTED' if n >= 2000 else 'UNSUPPORTED_LT_2000'))
        if n < 2000:
            continue
        label = 'primary_subgroup_' + tag
        fits.fit(label, where, first_stage_only=True)
        row = next(r for r in fits.results[label]['estimates'] if r['term'] == 'first_stage')
        fits.b.require(row['n'] == n and raw is not None and fits.m.np.isfinite(raw), 'Subgroup support mismatch')
        raw = float(raw) * 100 * fits.m.SD
        results.append(dict(row, family=family, subgroup=tag, raw_first_stage_pp=raw,
                            raw_minus_adjusted_pp=raw-row['coefficient'], checkpoint_origin=fits.origins[label]))
    for family in ('speed', 'rating', 'prior', 'month'):
        fits.b.require(sum(r['n'] for r in counts if r['family'] == family) == fits.base.PRIMARY_N,
                       'Subgroup family fails to partition primary sample: ' + family)
    fits.b.c.csv_out(fits.out / 'report/RUN7_SUBGROUP_FIRST_STAGES.csv', results)
    fits.b.c.csv_out(fits.out / 'report/RUN7_SUBGROUP_COUNTS.csv', counts)
    fits.b.save(fits.out / 'report/RUN7_SUMMARY.json', dict(supported_subgroups=len(results),
        all_raw_positive=all(r['raw_first_stage_pp'] > 0 for r in results),
        all_adjusted_positive=all(r['coefficient'] > 0 for r in results),
        all_95_lower_positive=all(r.get('ci95_low') is not None and r['ci95_low'] > 0 for r in results),
        score_unit=fits.m.SD, unsupported_groups_reported=True))


def split_summary(fits, jobs, definitions):
    rows = []
    for job, definition in zip(jobs, definitions):
        estimates = {r['term']: r for r in fits.results[job['name']]['estimates']}
        row = estimates['iv_y']
        rows.append(dict(row, group_definition=definition,
                         later_concession_rate_percent=estimates['rf_y']['mean_pp'],
                         later_concessions=estimates['rf_y']['events'],
                         first_stage=estimates['first_stage']['coefficient'],
                         first_stage_standard_error=estimates['first_stage']['standard_error']))
    fits.b.require(sum(row['n'] for row in rows) == fits.base.PRIMARY_N, 'Split does not partition primary sample')
    return rows


def experience_run(fits):
    yes = fits.fit('primary_ever_prior_yes', PRIMARY_WHERE + ' AND q.prior_choice_any_panel')
    no = fits.fit('primary_ever_prior_no', PRIMARY_WHERE + ' AND NOT q.prior_choice_any_panel')
    rows = split_summary(fits, [yes, no], ['Had an earlier competitive chooser-side opportunity in the observed panel',
                                          'No earlier competitive chooser-side opportunity in the observed panel'])
    contrast = fits.contrast(yes, no, 'short_ever_prior_yes_minus_no', 'primary_ever_prior_yes_minus_no')
    fits.b.c.csv_out(fits.out / 'report/RUN8_EVER_PRIOR_EXPERIENCE.csv', rows)
    fits.b.c.csv_out(fits.out / 'report/RUN8_EVER_PRIOR_CONTRASTS.csv', contrast)


def position_source(args, b, source, panels, out, conf):
    paths = [r['path'] for r in panels]
    def build(tmp):
        db = b.connect(tmp, args.memory_gb - 2)
        try:
            b.view(db, 'q', source)
            b.view(db, 'p', paths)
            n = db.execute('SELECT count(*) FROM q WHERE uniform_keep').fetchone()[0]
            stats = db.execute('''SELECT count(*),count(DISTINCT q.row_id),count(*) FILTER(WHERE
              q.recipient_id IS DISTINCT FROM p.disconnected_user_id
              OR q.opponent_id IS DISTINCT FROM p.chooser_user_id
              OR q.anchor_ms IS DISTINCT FROM p.api_last_move_at_ms
              OR q.received IS DISTINCT FROM p.kind_draw
              OR NOT coalesce(isfinite(p.engine_eval_cp_disconnected),false)
              OR p.engine_eval_cp_disconnected < -100)
              FROM q JOIN p USING(game_id) WHERE q.uniform_keep''').fetchone()
            b.require(stats == (n, n, 0), 'Position split joins must preserve every primary row and its roles/anchor/evaluation')
            b.copy(db, '''SELECT q.*,p.engine_eval_cp_disconnected::DOUBLE recipient_position_cp
              FROM q JOIN p USING(game_id) WHERE q.uniform_keep ORDER BY q.row_id''', tmp / 'source.parquet')
            return dict(rows=n, bands=['[-100,100)', '[100,infinity)'], stake_interactions=False)
        finally:
            db.close()
    folder, _ = b.stage(out / 'PRIVATE/position_two_groups', conf, build, [source] + paths)
    return folder / 'source.parquet'


def position_run(fits):
    src = position_source(fits.args, fits.b, fits.primary_source, fits.auth['panels'], fits.out, fits.conf)
    near = fits.fit('short_position_near_equal', PRIMARY_WHERE + ' AND q.recipient_position_cp < 100', source=src, reuse=False)
    ahead = fits.fit('short_position_ahead', PRIMARY_WHERE + ' AND q.recipient_position_cp >= 100', source=src, reuse=False)
    rows = split_summary(fits, [near, ahead], ['Recipient evaluation [-100,100) centipawns',
                                             'Recipient evaluation at least 100 centipawns'])
    contrast = fits.contrast(ahead, near, 'short_ahead_minus_near_equal')
    fits.b.c.csv_out(fits.out / 'report/RUN9_POSITION_GROUPS.csv', rows)
    fits.b.c.csv_out(fits.out / 'report/RUN9_POSITION_CONTRASTS.csv', contrast)
    fits.b.save(fits.out / 'report/RUN9_DEFINITION.json', dict(
        bands=['[-100,100)', '[100,infinity)'], separate_primary_specifications=True,
        joint_difference='ahead minus near equal; shared-player-or-date covariance',
        stakes_added=False, score_interactions=False,
        interpretation='Descriptive heterogeneity conditional on post-assignment board positions; does not inherit headline IV identification'))


def existing_ols(fits):
    path = Path(__file__).resolve().parent / 'authority/primary_receipt_kind_competitive_estimates.csv'
    if not path.exists():
        fits.b.save(fits.out / 'report/EXISTING_PRIMARY_OLS.json', dict(status='NOT_AVAILABLE', refit=False))
        return
    fits.b.require(fits.b.sha(path) == OLS_AUTHORITY_SHA, 'Existing primary OLS authority differs')
    with path.open(newline='') as f:
        rows = [r for r in csv.DictReader(f) if r['term'] == 'ols_grant_comp']
    fits.b.require(len(rows) == 1 and int(rows[0]['n']) == fits.base.PRIMARY_N, 'Existing primary OLS row differs')
    fits.b.c.csv_out(fits.out / 'report/EXISTING_PRIMARY_OLS.csv', [dict(rows[0],
        provenance='Verified pre-existing material-IV parent report', source_sha256=OLS_AUTHORITY_SHA, refit=False)])


def run_family(args, auth, out):
    fits = Fits(args, auth, out)
    primary = fits.primary()
    environment_share(args, fits.b, fits.source, fits.out, fits.conf)
    donor = validated_result(fits.old_run / 'PRIVATE/optional/donor_summary/result.json', fits.old_conf, fits.b)
    if donor is None:
        fits.old_optional.donor_summary(args, fits.out, fits.conf, fits.source, fits.scores)
        donor = fits.b.read(fits.out / 'report/ITEM11_DONOR_SUMMARY.json')
    fits.b.save(fits.out / 'report/COUNTS_OPPONENT_SCORE_HISTORY.json', donor)
    existing_ols(fits)
    environment_runs(fits, primary)
    earlier_runs(fits)
    material_run(fits)
    subgroup_runs(fits)
    experience_run(fits)
    if not args.skip_position_split:
        position_run(fits)
    fits.export()
    for record in auth['files']:
        fits.b.require(fits.b.signature(record['path']) == record['signature'], 'Authenticated input changed during short IV runs')
    summary = dict(status='COMPLETE', retained_runs=[4,5,6,7,8] + ([] if args.skip_position_split else [9]),
                   primary_exposures=fits.base.PRIMARY_N, primary_recipients=1877413,
                   primary_frame_report=str(fits.out / 'report/PRIMARY_FRAME.json'),
                   position_split_skipped=bool(args.skip_position_split), checkpoint_origins=fits.origins,
                   omitted=['recipient FE','compliers','competitive/noncompetitive scores','bias calibration',
                            '90-day IV experience split','four-band stake-interaction system'])
    fits.b.save(fits.out / 'report/IV_SHORT_STATUS.json', summary)
    return summary

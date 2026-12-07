"""Minimal A-list additions using the authenticated, unchanged v1 estimators.

Run in its own worker process. This module never modifies the original package
or its completed working directory. Missing old summaries are reported, not fit.
"""
from pathlib import Path
import hashlib
import importlib.util
import json
import math
import os
import sys

VERSION = '1.0.0'
PRIMARY_MANIFEST_SHA = 'a9952bf0e9043d1262d17793499df99c115b286fb229cc88f5106dff07eca232'
PRIMARY_N = 9736412
PRIMARY_PEOPLE = 1877413
REPEATED_WHERE = ('q.uniform_keep AND q.recipient_id IN '
                  '(SELECT recipient_id FROM q WHERE uniform_keep '
                  'GROUP BY recipient_id HAVING count(*)>=2)')


def _sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def load_frozen(package):
    """Check bytes before importing executable code from the original package."""
    package = Path(package).resolve()
    sys.dont_write_bytecode = True
    if _sha(package / 'CHECKSUMS.sha256') != PRIMARY_MANIFEST_SHA:
        raise RuntimeError('Original v1 package manifest differs')
    for line in (package / 'CHECKSUMS.sha256').read_text().splitlines():
        digest, name = line.split('  ', 1)
        path = (package / name).resolve()
        if not path.is_relative_to(package) or not path.is_file() or _sha(path) != digest:
            raise RuntimeError('Original package checksum differs: ' + name)
    for module in ('bootstrap', 'model_kernel', 'models'):
        if module in sys.modules:
            path = Path(sys.modules[module].__file__).resolve()
            if not path.is_relative_to(package):
                raise RuntimeError('Use an isolated A worker; foreign module loaded: ' + module)
    spec = importlib.util.spec_from_file_location('original_primary_companions_run', package / 'run.py')
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    return runner


def original_identity(runner, auth):
    """Exactly the v1 run.py identity; optional selection never changed its key."""
    return dict(version='1.0.0', parent=runner.PARENT, material=runner.MATERIAL,
                package=runner.b.sha(runner.ROOT / 'CHECKSUMS.sha256'),
                inputs=[{k: r[k] for k in ('path', 'bytes', 'sha256')} for r in auth['files']],
                history='uniform90_gap0', exposures='every eligible exposure', score_unit=runner.m.SD)


def validated_result(path, conf, b):
    """Read only completed, checksum-bound private results; never repair v1."""
    path = Path(path)
    receipt = path.parent / '_DONE.json'
    if not path.is_file() or not receipt.is_file():
        return None
    done = b.read(receipt)
    b.require(done.get('config_sha256') == conf, 'Old result has wrong configuration: ' + str(path))
    matches = [r for r in done.get('files', []) if r['path'] == path.name]
    b.require(len(matches) == 1, 'Old result missing from stage receipt: ' + str(path))
    rec = matches[0]
    b.require(path.stat().st_size == rec['bytes'] and b.sha(path) == rec['sha256'],
              'Old result checksum differs: ' + str(path))
    return b.read(path)


def validate_primary_result(runner, result):
    b, m = runner.b, runner.m
    actual = {r['term']: r for r in result['estimates']}
    for ref in b.read(runner.ROOT / 'authority/PRIMARY_REFERENCE.json'):
        row = actual[ref['term']]
        b.require(row['n'] == runner.PRIMARY_N and row['row_set_sha256'] == runner.PRIMARY_IDS,
                  'Cached primary row identities differ')
        b.require(row['history'] == 'uniform90_gap0' and
                  row['covariance'] == 'shared_account_OR_exposure_date_CR0', 'Cached primary method differs')
        for field in ('coefficient', 'standard_error'):
            # PRIMARY_REFERENCE.json preserves csv.DictReader values as strings.
            # Model checkpoints use JSON numbers. Normalize only these numeric
            # comparisons, as the original replay gate does, without changing
            # the cached results or relaxing the scientific tolerances.
            try:
                observed, expected = float(row[field]), float(ref[field])
            except (TypeError, ValueError, OverflowError) as exc:
                raise RuntimeError('Nonnumeric primary replay value: ' + ref['term'] + ' ' + field) from exc
            b.require(math.isfinite(observed) and math.isfinite(expected)
                      and m.np.isclose(observed, expected, rtol=2e-6, atol=2e-7),
                      'Cached primary replay differs: ' + ref['term'] + ' ' + field)


def environment_share(args, b, source, out, conf, expected_n=PRIMARY_N,
                      expected_people=PRIMARY_PEOPLE):
    def build(tmp):
        db = b.connect(tmp, args.memory_gb - 2)
        try:
            b.view(db, 'q', source)
            n, ids, people, bad, missing = db.execute('''
              SELECT count(*), count(DISTINCT row_id), count(DISTINCT recipient_id),
                count(*) FILTER (WHERE environment_supported IS NULL
                                  OR environment_supported NOT IN (true, false)),
                count(*) FILTER (WHERE NOT environment_supported)
              FROM q WHERE uniform_keep''').fetchone()
            b.require(n == ids == expected_n and people == expected_people,
                      'Environment share does not use the exact primary population')
            b.require(bad == 0, 'Invalid primary environment support indicator')
            result = dict(status='COMPLETE', exposures=n, recipients=people,
                          unsupported_exposures=missing, supported_exposures=n - missing,
                          unsupported_share=missing / n, unsupported_percent=100 * missing / n,
                          definition='Exposure-weighted primary q.uniform_keep; NOT environment_supported',
                          model_refit=False)
            b.save(tmp / 'result.json', result)
            return dict(rows=n)
        finally:
            db.close()
    folder, _ = b.stage(out / 'PRIVATE/environment_share', conf, build, [source])
    result = b.read(folder / 'result.json')
    b.save(out / 'report/A3_ENVIRONMENT_SUPPORT.json', result)
    return result


def fe_balance(args, runner, source, scores, out, conf):
    b, m, models = runner.b, runner.m, runner.models
    label = 'primary_repeated_FE_balance_eight_traits'
    src, sc = models.sample(args, out, conf, source, scores, label, REPEATED_WHERE, legacy=False)
    b.require(b.rows(src) >= 2000, 'Repeated-primary FE balance has fewer than 2,000 rows')
    job = m.job_for(out, conf, label, src, sc, legacy=False, recipient_fe=True, balance=True)
    job.update(outcomes=[], iv=False)
    with b.heartbeat('A7 recipient fixed-effect balance on eight primary traits'):
        m.fit(job)
    result = b.read(Path(job['output']) / 'result.json')
    b.require(len(result['joint_balance']) == 1 and len(result['joint_balance'][0]['traits']) == 8,
              'A7 eight-trait joint balance missing')
    joint = result['joint_balance'][0]
    b.require(joint['recipient_fe'] and joint['history'] == 'uniform90_gap0'
              and joint['balance_without_recipient_history_controls'], 'A7 wrong diagnostic specification')
    result['estimates'] = [common_balance_units(row, m.SD) for row in result['estimates']]
    b.c.csv_out(out / 'report/A7_FE_BALANCE_TRAITS.csv', result['estimates'])
    b.c.csv_out(out / 'report/A7_FE_BALANCE_JOINT.csv', result['joint_balance'])
    b.save(out / 'report/A7_FE_BALANCE.json', result)
    return result


def common_balance_units(row, common_unit):
    """Parallel display columns only; native estimates and joint test unchanged."""
    row = dict(row)
    native = row.get('native_residual_score_sd')
    available = isinstance(native, (float, int)) and math.isfinite(native) and native > 0
    row.update(common_score_unit=common_unit, common_unit_columns_available=available,
               common_unit_units='trait SD per ' + repr(common_unit) + ' score unit')
    if not available:
        row['common_unit_note'] = 'Native residual-score SD unavailable; no rescaling or additional fit performed'
        return row
    ratio = common_unit / native
    for field in ('coefficient', 'standard_error', 'ci95_low', 'ci95_high'):
        value = row.get(field)
        row['common_unit_' + field] = value * ratio if value is not None else None
    return row


def noncompetitive_three(args, runner, source, scores, out, conf):
    b, m, models = runner.b, runner.m, runner.models
    where = ('q.uniform_keep AND s.n_noncompetitive>=3 '
             'AND isfinite(s.adjusted_noncompetitive) AND isfinite(s.expected_noncompetitive)')
    label = 'primary_noncompetitive_min3'
    own = models.fit_one(args, out, conf, source, scores, label + '_own', where,
                         score='noncompetitive', legacy=False, minimum=3)
    pooled = models.fit_one(args, out, conf, source, scores, label + '_pooled_same_rows', where, legacy=False)
    b.require(own is not None and pooled is not None, 'A8 noncompetitive-three comparison is unsupported')
    results = []
    for job, own_score in ((own, True), (pooled, False)):
        estimates = b.read(Path(job['output']) / 'result.json')['estimates']
        for row in estimates:
            row = dict(row, own_score=own_score, minimum_alternative_donors=3,
                       alternative_score='noncompetitive', score_unit=m.SD)
            if row['term'] != 'iv_y':
                row['units'] = 'percentage points per common score unit'
            results.append(row)
    own_row = next(r for r in results if r['own_score'])
    pooled_row = next(r for r in results if not r['own_score'])
    b.require(own_row['row_set_sha256'] == pooled_row['row_set_sha256'], 'A8 paired row sets differ')
    contrasts = m.contrast(out, conf, own, pooled, label + '_own_minus_pooled',
                           ['first_stage', 'rf_y', 'iv_y'])
    b.c.csv_out(out / 'report/A8_NONCOMPETITIVE_MIN3.csv', results)
    b.c.csv_out(out / 'report/A8_NONCOMPETITIVE_MIN3_CONTRASTS.csv', contrasts)
    return dict(rows=own_row['n'], row_set_sha256=own_row['row_set_sha256'], contrasts=contrasts)


def summarize_old(runner, old_run, old_conf, out):
    """Export only statistics already present in validated original fit results."""
    b = runner.b
    first_stages, bases, availability = [], [], []
    labels = ['primary_material_strict_lt4'] + [
        'primary_' + definition + '_' + arm
        for definition in ('ever_prior', 'recent_prior') for arm in ('yes', 'no')]
    for label in labels:
        path = old_run / 'PRIVATE/models' / label / 'result.json'
        result = validated_result(path, old_conf, b)
        availability.append(dict(sample=label, available=result is not None, refit=False))
        if result is None:
            continue
        estimates = {r['term']: r for r in result['estimates']}
        first_stages.append(estimates['first_stage'])
        if label != 'primary_material_strict_lt4':
            row = estimates['rf_y']
            b.require('mean_pp' in row and 'events' in row, 'A5 cached raw base rate missing')
            bases.append(dict(sample=label, n=row['n'], recipients=row['recipients'],
                              later_concession_rate_percent=row['mean_pp'],
                              later_concessions=row['events'],
                              outcome='First later competitive choice; zero when no choice in complete window',
                              receipt_conditioning='All exposures in this prior-experience group',
                              iv_estimate=estimates['iv_y']['coefficient'],
                              iv_standard_error=estimates['iv_y']['standard_error']))
    if first_stages:
        b.c.csv_out(out / 'report/A4_EXISTING_SPLIT_FIRST_STAGES.csv', first_stages)
    if bases:
        b.c.csv_out(out / 'report/A5_EXISTING_SPLIT_BASE_RATES.csv', bases)
    path = old_run / 'PRIVATE/systems/primary_position_stakes/result.json'
    act = validated_result(path, old_conf, b)
    availability.append(dict(sample='primary_position_stakes', available=act is not None, refit=False))
    if act is not None:
        fs = act['first_stages']
        b.require(len(fs) == 6, 'A6 expected six conditional first stages')
        values = [r.get('conditional_F') for r in fs]
        complete = all(x is not None and runner.m.np.isfinite(x) for x in values)
        b.save(out / 'report/A6_EXISTING_MINIMUM_CONDITIONAL_F.json',
               dict(status='COMPLETE' if complete else 'UNSUPPORTED_CONDITIONAL_F',
                    minimum_conditional_F=min(values) if complete else None,
                    endogenous_columns=6, model_refit=False, first_stages=fs))
    b.save(out / 'report/EXISTING_SUMMARY_AVAILABILITY.json', availability)
    return availability


def run_family(args, auth, out):
    out = Path(out)
    (out / 'report').mkdir(parents=True, exist_ok=True)
    runner = load_frozen(args.primary_package)
    b, m = runner.b, runner.m
    import duckdb
    b.require(duckdb.__version__ == '1.3.2', 'A additions require frozen DuckDB 1.3.2')
    os.environ['UNIFORM90_WORKERS'] = str(min(10, args.workers))
    os.environ['UNIFORM90_FE_THREADS'] = str(min(4, args.workers))
    os.environ['UNIFORM90_MEMORY_GIB'] = str(args.memory_gb)
    old_identity = original_identity(runner, auth)
    old_conf = b.c.key(old_identity)
    old_run = Path(args.project) / 'derived/replication/primary_companions_v100_PRIVATE' / old_conf[:16]
    if (old_run / 'config.json').exists():
        b.require(b.read(old_run / 'config.json') == old_identity, 'Original companion configuration differs')
    identity = dict(version=VERSION, original_config_sha256=old_conf,
                    module_sha256=_sha(__file__), family='A_minimal_additions')
    conf = b.c.key(identity)
    b.save(out / 'config.json', identity)
    source, scores = Path(auth['source']), Path(auth['scores'])
    baseline = validated_result(old_run / 'PRIVATE/models/primary_main/result.json', old_conf, b)
    if baseline is not None:
        validate_primary_result(runner, baseline)
        b.save(out / 'report/PRIMARY_REPLAY.json', dict(status='PASSED', reused_original=True,
               original_config_sha256=old_conf, rows=runner.PRIMARY_N,
               row_set_sha256=runner.PRIMARY_IDS, estimates=baseline['estimates'], score_unit=m.SD))
    else:
        runner.replay(args, out, conf, source, scores, auth['authors'])
    support = environment_share(args, b, source, out, conf)
    balance = fe_balance(args, runner, source, scores, out, conf)
    old_pooled = validated_result(old_run / 'PRIVATE/models/primary_repeated_pooled/result.json', old_conf, b)
    if old_pooled is not None:
        b.require(old_pooled['estimates'][0]['row_set_sha256'] ==
                  balance['joint_balance'][0]['row_set_sha256'], 'New FE balance differs from old repeated-primary rows')
    optional = noncompetitive_three(args, runner, source, scores, out, conf) if args.include_optional else None
    summaries = summarize_old(runner, old_run, old_conf, out)
    m.export_models(out)
    for record in auth['files']:
        b.require(b.signature(record['path']) == record['signature'], 'Authenticated input changed during A additions')
    result = dict(status='COMPLETE', original_config_sha256=old_conf,
                  primary_replay='REUSED_VALIDATED' if baseline is not None else 'RECOMPUTED',
                  computed=['A3_environment_support', 'A7_FE_balance'] +
                           (['A8_noncompetitive_min3'] if optional else []),
                  optional_requested=bool(args.include_optional), summaries=summaries,
                  environment_unsupported_percent=support['unsupported_percent'],
                  original_package_and_run_modified=False)
    b.save(out / 'report/A_ADDITIONS_STATUS.json', result)
    return result

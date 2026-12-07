"""Verify the published December 2026 aggregate reports, without private data.

This is a release-specific scientific consistency check, not raw-data replication
or a test of causal identification. It never imports the private estimator,
reads private parquet paths in metadata, calls an API, or refits a model.

Usage: python scientific_verification.py /path/to/report
API: verify_report(report_directory) -> JSON-serializable summary; raises
VerificationError on the first inconsistent or missing scientific requirement.
"""
from pathlib import Path
import argparse
import csv
import json
import math
import sys

PRIMARY_N = 9_736_412
PRIMARY_PEOPLE = 1_877_413
MAIN_N = 41_513_719
MAIN_PEOPLE = 3_223_436
MAIN_CONCESSIONS = 570_422
COMPETITIVE_N = 15_186_844
SCORE_UNIT = 0.04979005187533171
ROW_HASH = '1d23d176d2e2de730343e6caead2b8d15b440c838c10188c658d830eca8d961d'
HISTORY = 'uniform90_gap0'
COVARIANCE = 'shared_account_OR_exposure_date_CR0'
Z95 = 1.959963984540054


class VerificationError(ValueError):
    pass


class Checks:
    def __init__(self, report):
        self.root = Path(report)
        self.count = 0

    def require(self, condition, message):
        self.count += 1
        if not condition:
            raise VerificationError(message)

    def close(self, actual, expected, message, rtol=2e-8, atol=2e-9):
        try:
            a, b = float(actual), float(expected)
        except (ValueError, TypeError, OverflowError) as exc:
            raise VerificationError(message + ': nonnumeric value') from exc
        self.require(math.isfinite(a) and math.isfinite(b)
                     and math.isclose(a, b, rel_tol=rtol, abs_tol=atol),
                     f'{message}: {actual!r} versus {expected!r}')

    def load(self, relative):
        path = self.root / relative
        self.require(path.is_file(), 'Missing report: ' + relative)
        with path.open(encoding='utf-8') as stream:
            if path.suffix == '.csv':
                return list(csv.DictReader(stream))
            return json.load(stream)

    def interval(self, row, coefficient='coefficient', se='standard_error',
                 lo='ci95_low', hi='ci95_high'):
        value, error = float(row[coefficient]), float(row[se])
        self.require(math.isfinite(error) and error >= 0, 'Invalid standard error')
        self.close(row[lo], value - Z95 * error, 'Normal interval lower bound')
        self.close(row[hi], value + Z95 * error, 'Normal interval upper bound')

    def matrix(self, matrix, names):
        n = len(names)
        self.require(len(set(names)) == n and len(matrix) == n
                     and all(len(row) == n for row in matrix), 'Covariance dimensions/names')
        for i in range(n):
            self.require(math.isfinite(matrix[i][i]) and matrix[i][i] >= -1e-12,
                         'Negative/nonfinite covariance diagonal')
            for j in range(i):
                self.close(matrix[i][j], matrix[j][i], 'Covariance symmetry', atol=1e-8)
                self.require(abs(matrix[i][j]) <= math.sqrt(max(0, matrix[i][i] * matrix[j][j]))
                             + 1e-8, 'Covariance violates pairwise Cauchy bound')


def _index(rows, keys):
    result = {}
    for row in rows:
        key = tuple(row[k] for k in keys)
        if key in result:
            raise VerificationError('Duplicate report row: ' + repr(key))
        result[key] = row
    return result


def _paired(c, rows, left, right):
    """Check contrast arithmetic and feasible covariance, not independence.

    The private joint influence data are not public. A difference SE cannot be
    independently reconstructed from marginal SEs alone; this check deliberately
    does not replace it with sqrt(SE_left**2 + SE_right**2).
    """
    c.require({r['term'] for r in rows} == {'first_stage', 'rf_y', 'iv_y'},
              'Paired contrast terms')
    for r in rows:
        a, b = left[r['term']], right[r['term']]
        c.require(int(r['left_n']) == int(a['n']) and int(r['right_n']) == int(b['n']),
                  'Paired contrast sample counts')
        c.close(r['coefficient'], float(a['coefficient']) - float(b['coefficient']),
                'Paired contrast direction')
        sa, sb, sd = (float(x['standard_error']) for x in (a, b, r))
        implied_cov = (sa * sa + sb * sb - sd * sd) / 2
        c.require(abs(implied_cov) <= sa * sb + 1e-10, 'Impossible paired contrast covariance')
        c.interval(r)


def verify_iv(c):
    frame = c.load('iv/PRIMARY_FRAME.json')
    replay = c.load('iv/PRIMARY_REPLAY.json')
    status = c.load('iv/IV_SHORT_STATUS.json')
    c.require(frame['status'] == replay['status'] == 'PASSED', 'Primary replay gate')
    c.require(frame['rows'] == PRIMARY_N and frame['recipients'] == PRIMARY_PEOPLE,
              'Primary population, not spaced population')
    c.require(frame['row_set_sha256'] == ROW_HASH and frame['history'] == HISTORY
              and frame['covariance'] == COVARIANCE, 'Primary identities and method')
    c.close(frame['score_unit'], SCORE_UNIT, 'Common instrument scale')
    for key in ('rows', 'recipients', 'row_set_sha256', 'history', 'covariance', 'score_unit'):
        c.require(replay[key] == frame[key], 'Replay/frame discrepancy: ' + key)
    c.require(status['status'] == 'COMPLETE' and status['retained_runs'] == [4, 5, 6, 7, 8, 9]
              and not status['position_split_skipped'], 'Retained IV scope')
    rows = c.load('iv/IV_MODEL_ESTIMATES.csv')
    indexed = _index(rows, ('sample', 'term'))
    def model(label):
        return {term: row for (sample, term), row in indexed.items() if sample == label}
    for r in rows:
        c.require(r['history'] == HISTORY and r['covariance'] == COVARIANCE,
                  'Nonprimary history or covariance in IV output')
        c.close(r['score_sd'], SCORE_UNIT, 'IV common score unit')
        c.interval(r)
    for label in {r['sample'] for r in rows}:
        m = model(label)
        if 'iv_y' in m:
            # FS and RF are pp per score unit; IV is pp per receipt.
            c.close(m['rf_y']['coefficient'], float(m['first_stage']['coefficient'])
                    * float(m['iv_y']['coefficient']) / 100, 'FS × IV = RF: ' + label)
    for r in replay['estimates']:
        target = indexed['primary_main', r['term']]
        c.require(int(target['n']) == PRIMARY_N, 'Headline row count')
        for key in ('coefficient', 'standard_error'):
            c.close(target[key], r[key], 'Headline/replay estimate')
    c.close(model('primary_main')['iv_y']['coefficient'], 0.32176150816009785,
            'Released primary headline anchor')
    for filename, left, right in (
        ('RUN4_ENVIRONMENT_CONTRASTS.csv', 'primary_main', 'primary_without_environment'),
        ('RUN5_EARLIER_SCORE_CONTRASTS.csv', 'primary_alltime_before_supported', 'primary_before_only'),
        ('RUN8_EVER_PRIOR_CONTRASTS.csv', 'primary_ever_prior_yes', 'primary_ever_prior_no'),
        ('RUN9_POSITION_CONTRASTS.csv', 'short_position_ahead', 'short_position_near_equal')):
        _paired(c, c.load('iv/' + filename), model(left), model(right))
    for label in ('primary_before_only', 'primary_alltime_before_supported'):
        c.require(int(model(label)['iv_y']['n']) == 8_292_308, 'Earlier-score common supported sample')
    c.require(model('primary_before_only')['iv_y']['row_set_sha256'] ==
              model('primary_alltime_before_supported')['iv_y']['row_set_sha256'],
              'Earlier/all-time rows must be identical')
    c.require(int(model('primary_material_strict_lt4')['iv_y']['n']) == 8_888_150,
              'Strict material restriction sample')
    for filename in ('RUN8_EVER_PRIOR_EXPERIENCE.csv', 'RUN9_POSITION_GROUPS.csv'):
        group = c.load('iv/' + filename)
        c.require(len(group) == 2 and sum(int(r['n']) for r in group) == PRIMARY_N,
                  'Split must partition primary exposures: ' + filename)
        c.require(sum(int(r['events']) for r in group) == 167_434, 'Split concession events')
        for r in group:
            c.close(r['mean_pp'], 100 * int(r['events']) / int(r['n']), 'Overall group mean')
            c.close(r['coefficient'], model(r['sample'])['iv_y']['coefficient'], 'Split model export')
    definition = c.load('iv/RUN9_DEFINITION.json')
    c.require(definition['bands'] == ['[-100,100)', '[100,infinity)']
              and definition['separate_primary_specifications']
              and not definition['stakes_added'] and not definition['score_interactions'],
              'Two-group position model, not old four-band stake system')
    balance = c.load('iv/IV_BALANCE_JOINT.csv')
    c.require(len(balance) == 2, 'Two environment balance tests')
    for r in balance:
        c.require(int(r['n']) == PRIMARY_N and int(r['df']) == 8
                  and len(json.loads(r['traits'])) == 8
                  and r['balance_without_recipient_history_controls'] == 'True',
                  'Eight immediate-90-day traits, histories omitted for balance')
    groups = c.load('iv/RUN7_SUBGROUP_FIRST_STAGES.csv')
    c.require(len(groups) == 31, '31 primary subgroups, not 30 spaced groups')
    for r in groups:
        c.require(float(r['coefficient']) > 0 and float(r['ci95_low']) > 0
                  and float(r['raw_first_stage_pp']) > 0, 'Subgroup first-stage positivity')
    counts = c.load('iv/RUN7_SUBGROUP_COUNTS.csv')
    for family in {r['family'] for r in counts}:
        subset = [r for r in counts if r['family'] == family]
        c.require(sum(int(r['n']) for r in subset) == PRIMARY_N, 'Subgroup partition: ' + family)
        c.require(sum(int(r['receipts']) for r in subset) == 258_601, 'Subgroup receipt count')
    donor = c.load('iv/COUNTS_OPPONENT_SCORE_HISTORY.json')
    c.require(donor == c.load('iv/ITEM11_DONOR_SUMMARY.json'), 'Duplicate donor summary consistency')
    c.require(donor['exposures'] == PRIMARY_N and donor['spacing_days'] == 0,
              'Donor counts use primary exposures')
    c.close(donor['total_donor_links'], donor['strictly_before_links'] +
            donor['strictly_after_links'] + donor['links_during_exposure'], 'Donor link partition')
    c.close(donor['mean_other_decisions'], donor['total_donor_links'] / PRIMARY_N, 'Mean donor history')
    c.close(donor['donor_link_after_share'], donor['strictly_after_links'] / donor['total_donor_links'],
            'Pooled after-link share')
    c.require(donor['median_other_decisions'] == 42, 'Primary donor median, not spaced median')
    env = c.load('iv/A3_ENVIRONMENT_SUPPORT.json')
    c.require(env['exposures'] == PRIMARY_N and env['unsupported_exposures'] == 1_137_037
              and env['supported_exposures'] + env['unsupported_exposures'] == PRIMARY_N,
              'Primary environment support counts')
    c.close(env['unsupported_percent'], 100 * env['unsupported_exposures'] / PRIMARY_N,
            'Environment missing percentage')
    return 'Primary identity, split samples, IV arithmetic, paired contrasts, subgroups and counts'


def verify_interval(c):
    frame = c.load('interval/PRIMARY_FRAME.json')
    ivframe = c.load('iv/PRIMARY_FRAME.json')
    for key in ('rows', 'recipients', 'row_set_sha256', 'history', 'covariance', 'score_unit',
                'source_sha256', 'scores_sha256'):
        c.require(frame[key] == ivframe[key], 'Interval/IV same source: ' + key)
    events = c.load('interval/EVENT_INDEX.json')
    c.require(events['main_rows'] == MAIN_N and events['competitive_rows'] == COMPETITIVE_N
              and events['original_main_panel_count_verified'], 'Interval event census')
    chronology = c.load('interval/CHRONOLOGY_REPLAY.json')
    c.require(chronology['status'] == 'PASSED' and chronology['rows'] == PRIMARY_N
              and chronology['first_choice_identity_verified'], 'Interval chronology replay')
    c.require(sum(r['rows'] for r in chronology['shards']) == PRIMARY_N
              and all(r['passed'] for r in chronology['shards']), 'Chronology shard coverage')
    cem = c.load('interval/CEM_REPLAY.json')
    base = c.load('interval/PRIMARY_MATCHED_REPLAY.csv')[0]
    c.require(cem['status'] == 'PASSED' and cem['exact_D10_CEM'] and cem['rows'] == PRIMARY_N
              and int(base['rows']) == PRIMARY_N, 'Primary D10 CEM replay')
    c.close(base['coefficient'], cem['reference_coefficient'], 'CEM reference effect')
    c.close(base['standard_error'], cem['reference_standard_error'], 'CEM reference SE')
    cov = c.load('interval/RUN10_INTERVAL_COVARIANCE.json')
    c.require(cov['covariance_definition'] == COVARIANCE
              and cov['covariance_units'] == 'unscaled probability coefficients', 'Joint interval covariance units')
    names = ['hours_0_6', 'hours_6_24', 'days_1_7', 'days_7_30', 'days_30_90']
    c.require(cov['names'] == names, 'Five interval ordering')
    c.matrix(cov['covariance'], names)
    rows = c.load('interval/RUN10_INTERVAL_PROFILE.csv')
    c.require([r['interval'] for r in rows] == names, 'Interval result ordering')
    for i, r in enumerate(rows):
        c.require(int(r['full_exposures']) == PRIMARY_N and int(r['rows']) == int(r['reached_exposures'])
                  and int(r['rows']) == int(r['received_reached']) + int(r['claimed_reached']),
                  'Reached-only interval sample counts')
        c.require(int(r['treated_overlap']) <= int(r['treated_total']) <= int(r['rows'])
                  and int(r['overlap_rows']) <= int(r['rows']), 'CEM overlap support')
        c.close(r['coefficient'], float(r['treated_mean_percent']) -
                float(r['matched_control_mean_percent']), 'CEM ATT difference of means')
        c.close(float(r['standard_error']) ** 2, 10_000 * cov['covariance'][i][i],
                'Interval joint covariance reproduces marginal SE')
        c.interval(r)
    return 'Shared primary frame, chronology/CEM replay, reached-only counts and joint interval covariance'


def verify_b(c):
    method = c.load('b/B1_METHOD.json')
    replay = c.load('b/B1_BASELINE_REPLAY.json')
    c.require(method['status'] == 'COMPLETE' and method['primary_model'] == 'three_regions'
              and method['rows'] == MAIN_N and method['choosers'] == MAIN_PEOPLE
              and method['concessions'] == MAIN_CONCESSIONS, 'Three-region main sample')
    c.require(method['paper_regions'] == ['clearly_worse', 'competitive'],
              'Paper comparison excludes intermediate region but model retains it')
    c.require(replay['status'] == 'PASSED' and replay['n'] == MAIN_N
              and replay['maximum_coefficient_difference'] < 1e-7
              and replay['maximum_covariance_difference'] < 1e-6, 'Original B regression replay')
    raw = c.load('b/B1_RAW_POSITION_STAGE.csv')
    c.require(len(_index(raw, ('position', 'stage'))) == 40
              and sum(int(r['opportunities']) for r in raw) == MAIN_N
              and sum(int(r['concessions']) for r in raw) == MAIN_CONCESSIONS, 'Raw 5×8 cells partition main panel')
    for r in raw:
        c.close(r['rate_percent'], 100 * int(r['concessions']) / int(r['opportunities']), 'Raw cell rate')
    cov = c.load('b/B1_COVARIANCE_three_regions.json')
    c.matrix(cov['covariance'], cov['names'])
    names = {name: i for i, name in enumerate(cov['names'])}
    coeffs = c.load('b/B1_ALL_COEFFICIENTS.csv')
    for r in coeffs:
        if r['status'] == 'ESTIMATED':
            i = names[r['contrast']]
            c.close(r['estimate'], cov['beta'][i], 'B coefficient export')
            c.close(float(r['se']) ** 2, cov['covariance'][i][i], 'B coefficient covariance')
    panels = {name: c.load('b/B1_PANEL_' + name + '.csv') for name in 'ABC'}
    for values in panels.values():
        for r in values:
            c.require(r['model'] == 'three_regions', 'Old baseline result in new B panels')
            if r['status'] == 'ESTIMATED':
                c.interval(r, 'estimate', 'se')
    for r in panels['B']:
        if r['panel'] == 'B_late':
            i, j = (names[f'stage_{stage}:{r["region"]}'] for stage in ('81_plus', '41_80'))
            c.close(r['estimate'], cov['beta'][i] - cov['beta'][j], 'B late contrast value')
            c.close(float(r['se']) ** 2, cov['covariance'][i][i] + cov['covariance'][j][j]
                    - 2 * cov['covariance'][i][j], 'B late contrast joint covariance')
    rates = {r['contrast']: float(r['estimate']) for r in panels['A'] if r['panel'] == 'A_rates'}
    c.require(len(rates) == 5, 'All five adjusted position bins')
    for r in panels['A']:
        if r['panel'] == 'A_steps':
            a, b = r['contrast'].split(' minus ')
            c.close(r['estimate'], rates[a] - rates[b], 'Adjusted position step')
    return 'Full main sample, three-region model, original replay and joint coefficient contrasts'


def verify_d(c):
    status = c.load('d/D_STATUS.json')
    c.require(status == {'D1': 'COMPUTED', 'D2': 'COMPUTED'}, 'Badge outcomes complete')
    pop = c.load('d/D1_BADGE_POPULATION.json')
    coverage = c.load('d/D1_COVERAGE.csv')
    c.require(pop['accounts'] == MAIN_PEOPLE and sum(int(r['accounts']) for r in coverage) == MAIN_PEOPLE,
              'Population badge coverage, not old selected cohort')
    c.require(pop['selected_accounts'] == pop['observed_profiles'] + pop['selected_nonreturns']
              and pop['supported_accounts'] + pop['unsupported_accounts'] == MAIN_PEOPLE,
              'Profile response and support partitions')
    c.close(pop['raw_observed_rate_percent'], 100 * pop['observed_patrons'] / pop['observed_profiles'],
            'Observed badge percentage')
    denom = pop['sum_observed_weights'] + pop['sum_nonreturn_weights']
    numer = pop['available_profile_supported_Hajek_rate_percent'] / 100 * pop['sum_observed_weights']
    for observed, expected in zip(pop['sampled_support_nonresponse_envelope_percent'],
                                  [100 * numer / denom, 100 * (numer + pop['sum_nonreturn_weights']) / denom]):
        c.close(observed, expected, 'Sampling-weight nonresponse envelope')
    reduced = c.load('d/D2_REDUCED_REPLAY.json')
    full = c.load('d/D2_FULL_CONTROLS.json')
    c.require(reduced['status'] == 'REPRODUCED' and reduced['n'] == full['accounts'] == 462_569
              and reduced['cells'] == full['cells'] == 24 and reduced['original_match_cells_retained'],
              'Identical frozen tenure cohort/cells')
    c.require(full['all_post365_compositions'].startswith('NOT_RUN'), 'Preserve full-panel composition timing')
    c.require(len(full['models']) == 2, 'HC1 and CR1 tenure reports')
    for m in full['models']:
        names, matrix = m['kept_names'], m['covariance']
        c.matrix(matrix, names)
        c.require(m['model']['n'] == 462_569 and 'log_age' in names, 'Tenure full controls and baseline age')
        rows = {r['variable']: r for r in m['coefficients'] if r['status'] == 'estimated'}
        for name, r in rows.items():
            c.close(float(r['se_pp']) ** 2, matrix[names.index(name)][names.index(name)],
                    'Tenure coefficient covariance')
        contrast = m['contrast']
        a, b = contrast['first'], contrast['second'];i, j = names.index(a), names.index(b)
        c.close(contrast['difference_pp'], rows[a]['coefficient_pp'] - rows[b]['coefficient_pp'],
                'Tenure competitive-minus-lost value')
        c.close(contrast['se_pp'] ** 2, matrix[i][i] + matrix[j][j] - 2 * matrix[i][j],
                'Tenure difference uses joint covariance')
    return 'Population badge coverage, response envelope and fixed tenure-cohort covariance checks'


def verify_e(c):
    results = c.load('e/RESULTS.json')
    inputs = c.load('e/INPUT_AUDIT.json')
    cohort = c.load('e/COHORT_AUDIT.json')
    support = c.load('e/CELL_SUPPORT.json')
    rows = c.load('e/E1_PERSISTENCE.csv')
    c.require(results['status'] == 'E1_FULL_COHORT_POINT_ESTIMATES_COMPLETE'
              and results['point_estimates_only'] and results['raw_baseline_reproduced'], 'Persistence scope/replay')
    c.require(inputs['main_opportunities'] == MAIN_N and inputs['main_concessions'] == MAIN_CONCESSIONS
              and all(inputs[k] == 0 for k in ('invalid_rows', 'author_rows', 'opportunities_below_two_plies')),
              'Persistence main-panel input audit')
    expected = {'accounts': 665720, 'opportunities': 10058104, 'concessions': 245534,
                'prior_conceders': 62563, 'no_prior_conceders': 603157}
    c.require(results['cohort'] == cohort['observed'] == expected
              and expected['prior_conceders'] + expected['no_prior_conceders'] == expected['accounts'],
              'Full returning persistence cohort, not established-player subset')
    c.require(results['reference_competitive_opportunities'] == COMPETITIVE_N
              and all(support[k] == 0 for k in ('unsupported_account_cells', 'unsupported_opportunities',
                                              'affected_cohort_accounts')), 'Other-account reference support')
    c.require(len(rows) == 2, 'Two persistence weightings')
    for r, reference in zip(rows, ('raw_equal', 'raw_total_opportunity_weighted')):
        c.require(int(r['accounts']) == 665_720, 'Persistence account count')
        c.close(r['unadjusted'], cohort['expected'][reference], 'Raw correlation replay', atol=1e-10)
        c.close(r['adjusted_minus_unadjusted'], float(r['adjusted']) - float(r['unadjusted']),
                'Persistence adjustment difference')
        c.require(-1 <= float(r['adjusted']) <= 1 and not any('se' in k for k in r),
                  'Correlation range and no invented bootstrap SE')
    return 'Full persistence cohort, raw replay, other-account support and point-only adjustment'


def verify_report(report_directory):
    c = Checks(report_directory)
    status = c.load('STATUS.json')
    c.require(status['status'] == 'REQUESTED_CHECKS_COMPLETE'
              and set(status['families']) == {'iv', 'interval', 'b', 'd', 'e'}
              and all(x in ('COMPLETE', 'REUSED_VERIFIED_COMPLETE') for x in status['families'].values()),
              'All retained families complete')
    results = {}
    for label, verify in (('iv', verify_iv), ('interval', verify_interval), ('b', verify_b),
                          ('d', verify_d), ('e', verify_e)):
        before = c.count
        results[label] = {'status': 'PASSED', 'checks': 0, 'scope': verify(c)}
        results[label]['checks'] = c.count - before
    return {'status': 'PASSED', 'checks': c.count, 'families': results,
            'limitation': 'Aggregate report consistency and recorded replay evidence only; '
                          'not raw-data replication, external authentication, or causal-identification validation.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('report_directory', type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify_report(args.report_directory), indent=2))
    except (VerificationError, KeyError, OSError, ValueError) as exc:
        print(json.dumps({'status': 'FAILED', 'reason': str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

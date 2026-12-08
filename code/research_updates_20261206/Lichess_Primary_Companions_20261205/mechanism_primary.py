"""Item 6: original four-band/stakes system on the primary exposure sample.

This is an adaptation of Mating_Material_Three_Runs_v1_0_0/code/systems.py
at repository commit d54991eeac7e36a471be0e410d5e07135e292056. The statistical
system is unchanged; eligibility and nuisance histories now use primary rows.
"""
from pathlib import Path
import gc
import shutil
import sys

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import bootstrap as b
import model_kernel as kernel
import models


def col(path, key):
    return pq.ParquetFile(path).read(columns=[key], use_threads=False).column(0).to_numpy(zero_copy_only=False)


def act_modifiers(board, giver_cost, recipient_benefit):
    board = np.asarray(board, float)
    giver_cost = np.asarray(giver_cost, float)
    recipient_benefit = np.asarray(recipient_benefit, float)
    b.require(board.ndim == 1 and giver_cost.shape == board.shape and recipient_benefit.shape == board.shape, 'Act feature dimensions differ')
    b.require(np.isfinite(board).all() and np.all(board >= -100), 'Noncompetitive or missing act evaluation')
    b.require(np.isfinite(giver_cost).all() and np.all(giver_cost > 0), 'Invalid giver cost')
    b.require(np.isfinite(recipient_benefit).all() and np.all(recipient_benefit > 0), 'Invalid recipient benefit')
    band = np.searchsorted([0, 100, 300], board, side='right')
    mods = [(band == j).astype(float) for j in range(4)]
    mods += [(giver_cost - giver_cost.mean()) / 5, (recipient_benefit - recipient_benefit.mean()) / 5]
    return band, mods


def prepare_features(a, run, conf, src):
    records = a.material_panels
    b.require(len(records) == 24, 'Need the 24 authenticated material-corrected main panels')
    paths = [r['path'] for r in records]
    def build(tmp):
        db = b.connect(tmp / 'spill', min(4., a.memory_gb - 2))
        try:
            b.view(db, 'q', src)
            b.view(db, 'p', paths)
            b.copy(db, '''SELECT q.row_id, p.engine_eval_cp_disconnected::DOUBLE board_cp,
              (q.recipient_id=p.disconnected_user_id AND q.opponent_id=p.chooser_user_id
               AND q.received IS NOT DISTINCT FROM p.kind_draw) identity_ok,
              p.chooser_win_premium_v2::DOUBLE giver_cost,
              p.chooser_draw_payoff_v2::DOUBLE giver_draw,
              p.chooser_win_payoff_v2::DOUBLE giver_win,
              CASE p.disconnected_color WHEN 'white' THEN p.white_win_premium_v2
                WHEN 'black' THEN p.black_win_premium_v2 END::DOUBLE recipient_benefit,
              CASE p.disconnected_color WHEN 'white' THEN p.white_draw_ratingdiff_v2
                WHEN 'black' THEN p.black_draw_ratingdiff_v2 END::DOUBLE recipient_draw,
              CASE p.disconnected_color WHEN 'white' THEN p.white_win_ratingdiff_v2
                WHEN 'black' THEN p.black_win_ratingdiff_v2 END::DOUBLE recipient_win
              FROM q JOIN p USING(game_id) ORDER BY q.row_id''', tmp / 'features.parquet')
            b.require(b.rows(tmp / 'features.parquet') == b.rows(src), 'Act join incomplete or duplicated')
            b.view(db, 'f', tmp / 'features.parquet')
            b.require(db.execute('SELECT count(*) FROM (SELECT row_id FROM f GROUP BY 1 HAVING count(*)<>1)').fetchone()[0] == 0, 'Act join repeats an exposure')
            b.require(db.execute('SELECT count(*) FROM f WHERE NOT coalesce(identity_ok,FALSE)').fetchone()[0] == 0, 'Act role or receipt mismatch')
            b.require(db.execute('''SELECT count(*) FROM f WHERE NOT coalesce(
              isfinite(board_cp) AND board_cp>=-100 AND isfinite(giver_cost) AND isfinite(recipient_benefit)
              AND giver_cost>0 AND recipient_benefit>0
              AND abs(giver_win-giver_draw-giver_cost)<1e-7
              AND abs(recipient_win-recipient_draw-recipient_benefit)<1e-7,FALSE)''').fetchone()[0] == 0,
              'Act board/payoff identities failed; no available-case deletion allowed')
        finally:
            db.close()
        b.require(np.array_equal(col(src, 'row_id'), col(tmp / 'features.parquet', 'row_id')), 'Act features are not in source order')
        return dict(rows=b.rows(src), controls_added=['three band indicators', 'two centered stakes'], no_post_assignment_sample_selection=True)
    out, _ = b.stage(run / 'PRIVATE/primary_act_features', conf, build, [src] + paths)
    return out / 'features.parquet'


def extended_buffer(job, root, extra):
    allocate = kernel.allocate_design
    kernel.allocate_design = lambda path, n, p: kernel.disk.disk_matrix(path, n, p)
    try:
        value, groups, actors, targets, meta, events = kernel.build_buffer(job, root)
    finally:
        kernel.allocate_design = allocate
    k = len(targets)
    keys = list(extra)
    out = kernel.disk.disk_matrix(root / 'extended.dat', len(value), value.shape[1] + len(keys))
    for j in range(k): out[:, j] = value[:, j]
    for j, key in enumerate(keys):
        v = np.asarray(extra[key], float)
        b.require(v.shape == (len(value),) and np.isfinite(v).all(), 'Invalid act target ' + key)
        out[:, k + j] = v
    for j in range(k, value.shape[1]): out[:, j + len(keys)] = value[:, j]
    del value
    gc.collect()
    (root / 'design.dat').unlink(missing_ok=True)
    return out, groups, actors, targets + keys, meta, events


def meat_factory(actors, root):
    """Frozen shared-player-OR-exposure-date CR0, including cross-role links."""
    from fast_covariance import covariance
    calls = [0]
    def meat(score):
        score = np.asarray(score, float)
        if score.ndim == 1: score = score[:, None]
        b.require(len(score) == len(actors['row_id']) and np.isfinite(score).all(), 'Invalid act influence matrix')
        calls[0] += 1
        d = root / ('act_cov_' + str(calls[0])); d.mkdir()
        names = ['v' + str(k) for k in range(score.shape[1])]
        with pq.ParquetWriter(d / 'scores.parquet', pa.schema([(k, pa.int64()) for k in actors] + [(k, pa.float64()) for k in names]), compression='zstd') as writer:
            for lo in range(0, len(score), 65536):
                hi = min(len(score), lo + 65536)
                data = {k: np.asarray(v[lo:hi], np.int64) for k, v in actors.items()}
                data.update({k: score[lo:hi, j] for j, k in enumerate(names)})
                writer.write_table(pa.table(data))
        variance = covariance(d / 'scores.parquet', names, d / 'work', memory=1.5, buckets=16)
        shutil.rmtree(d)
        return variance
    return meat


def fit_act(a, run, conf, src, scores, features, label='primary_position_stakes'):
    stat_path = Path(kernel.__file__).resolve().parents[1] / 'vendor/uniform/original/vendor/vendor_primary/upstream/vendor/r9b/code'
    sys.path.insert(0, str(stat_path))
    import r9b_common as stat
    b.require(np.isclose(stat.COMMON_SD, kernel.SD, rtol=0, atol=1e-15), 'Score unit mismatch')
    job = kernel.job_for(run, conf, label, src, scores, legacy=False)
    def build(tmp):
        b.require(np.array_equal(col(features, 'row_id'), col(src, 'row_id')), 'Act feature row IDs differ')
        D = col(src, 'received').astype(float)
        band, mods = act_modifiers(col(features, 'board_cp'), col(features, 'giver_cost'), col(features, 'recipient_benefit'))
        people = col(src, 'recipient_id')
        for j in range(4):
            b.require(int(D[band == j].sum()) >= 20, 'An act band has fewer than twenty receipts')
            for arm in (0, 1):
                b.require(len(np.unique(people[(band == j) & (D == arm)])) >= 30, 'An act band has fewer than thirty recipients in an arm')
        counts = [int((band == j).sum()) for j in range(4)]
        z = col(scores, 'adjusted_A')
        extra = {}
        for j, mod in enumerate(mods):
            extra['z_act_' + str(j)] = z * mod
            extra['d_act_' + str(j)] = D * mod
        ctrl = dict(giver_cost_5=mods[4], recipient_benefit_5=mods[5])
        ctrl.update({'band_' + str(j): band == j for j in (1, 2, 3)})
        value, groups, actors, targets, meta, events = extended_buffer(job, tmp, extra)
        work = kernel.disk.disk_matrix(tmp / 'act_design.dat', len(value), value.shape[1] + len(ctrl))
        for j in range(value.shape[1]): work[:, j] = value[:, j]
        for j, (key, v) in enumerate(ctrl.items()):
            v = np.asarray(v, float)
            work[:, value.shape[1] + j] = (v - v.mean()) / max(float(v.std()), 1e-12)
        meta['controls'] += list(ctrl)
        del value, extra, ctrl, mods, z, D, people, band
        gc.collect()
        res, rank, diag = kernel.project(work, groups, len(targets), tmp)
        del work, groups
        gc.collect()
        fields = {k: res[:, j] for j, k in enumerate(targets)}
        # Standalone z/received are unused targets, never nuisance controls.
        Z = np.column_stack([fields['z_act_' + str(j)] for j in range(6)])
        DD = np.column_stack([fields['d_act_' + str(j)] for j in range(6)])
        meat = meat_factory(actors, tmp)
        fs = stat.first_stage_system(DD, Z, meat)
        beta, V, info = stat.multi_iv(fields['y'], DD, Z, meat)
        meta.update(continuous_control_rank=rank, band_counts=counts,
            giver_cost_mean=float(col(features, 'giver_cost').mean()),
            recipient_benefit_mean=float(col(features, 'recipient_benefit').mean()),
            opponents=len(np.unique(actors['opponent_id'])),
            account_clusters=len(np.union1d(actors['recipient_id'], actors['opponent_id'])),
            date_clusters=len(np.unique(actors['date'])),
            estimand_warning='Bands and stake interactions condition on opponent assignment outcomes; this heterogeneity model does not inherit the headline IV identification. Nominal intervals.',
            score_unit=float(kernel.SD))
        terms = ['band_' + str(j) for j in range(4)] + ['giver_cost_per_5', 'recipient_benefit_per_5']
        weights = {term: np.eye(6)[j] for j, term in enumerate(terms)}
        contrast = np.zeros(6)
        contrast[:2] = -np.asarray(counts[:2], float) / sum(counts[:2])
        contrast[3] = 1
        weights['well_ahead_minus_near_equal'] = contrast
        estimates = [dict(meta, outcome='y', term=term, **kernel.inference90(float(w @ beta), float(w @ V @ w), 100)) for term, w in weights.items()]
        for r in fs: r.update(sample=label, n=len(res), score_unit=float(kernel.SD))
        b.save(tmp / 'result.json', dict(estimates=estimates, first_stages=fs,
            system=[dict(meta, outcome='y', terms=terms, coefficients=beta.tolist(), covariance_matrix=V.tolist(), **info)],
            source_definition='Primary q.uniform_keep, every eligible exposure, immediate 90-day recipient histories and volume',
            bands=['[-100,0)', '[0,100)', '[100,300)', '[300,+infinity)'],
            ordinary_placebo_rerun=False))
        b.save(tmp / 'numerical_diagnostics.json', diag)
        del res, fields, Z, DD, actors
        gc.collect()
        for name in ('design.dat', 'extended.dat', 'residual.dat', 'act_design.dat'): (tmp / name).unlink(missing_ok=True)
        return dict(rows=b.rows(src), endogenous_columns=6, excluded_instruments=6)
    out, _ = b.stage(run / 'PRIVATE/systems' / label, conf, build, [src, scores, features])
    return out


def run_items(a, run, conf, source, scores, items):
    if '6' not in set(map(str, items)): return
    src, sc = models.sample(a, run, conf, source, scores, 'primary_main', 'q.uniform_keep', legacy=False)
    b.require(b.rows(src) == 9736412, 'Primary act sample must have 9,736,412 exposures')
    features = prepare_features(a, run, conf, src)
    out = fit_act(a, run, conf, src, sc, features)
    result = b.read(out / 'result.json')
    shutil.copy2(out / 'result.json', run / 'report/ITEM06_POSITION_STAKES.json')
    b.c.csv_out(run / 'report/ITEM06_POSITION_STAKES.csv', result['estimates'])
    b.c.csv_out(run / 'report/ITEM06_CONDITIONAL_FIRST_STAGES.csv', result['first_stages'])

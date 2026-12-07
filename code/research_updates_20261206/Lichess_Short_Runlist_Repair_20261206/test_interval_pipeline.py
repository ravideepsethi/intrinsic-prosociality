"""Small end-to-end panel bridge and chronological replay, never private data."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import os
import csv
import io
import shutil
import tempfile
import unittest
import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import interval_primary as ip
from a_additions import load_frozen


class IntervalPipelineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = load_frozen(Path(os.environ['LICHESS_PRIMARY_PACKAGE']))
        cls.b = cls.base.b
        os.environ['UNIFORM90_WORKERS'] = '2'
        os.environ['UNIFORM90_MEMORY_GIB'] = '8'

    def test_panel_bridge_six_searches_and_saved_primary_identity(self):
        n = 96
        qrows, events = [], []
        for ix in range(n):
            person, opponent = (ix + 1 if ix % 3 else -ix - 1), 10000 + ix
            anchor = 1706745600000 + (ix % 5) * ip.DAY
            received = bool(ix % 2)
            gid = f'E{ix:07}'
            q = dict(row_id=ix, game_id=gid, recipient_id=person, opponent_id=opponent,
                anchor_ms=anchor, archive_start_ms=anchor - 60000, received=received,
                recipient_rating=1450., opponent_rating=1450., tc_base_s=300, tc_inc_s=3,
                month_code=0, y=bool(ix % 3 == 0), reached=True,
                outcome_gid=f'F{ix:06}0', outcome_t=anchor + 10000,
                outcome_start=anchor + 5000, outcome_opponent=20000 + ix)
            qrows.append(q)
            def event(g, j, i, t, start, y, ordinal):
                return dict(game_id=g, chooser_user_id=j, disconnected_user_id=i,
                    api_last_move_at_ms=t, utc_ms=start, archive_ordinal=ordinal, kind_draw=y,
                    engine_eval_cp_disconnected=0., chooser_draw_payoff_v2=0.,
                    fair_competitive=True, tournament_like_event=False,
                    chooser_username_norm='x'+str(j), disconnected_username_norm='x'+str(i))
            events.append(event(gid, opponent, person, anchor, anchor - 60000, received, 0))
            events.append(event(f'B{ix:07}', person, 30000 + ix, anchor + 1000, anchor - 1, True, 1))
            events.append(event(f'S{ix:07}', person, opponent, anchor + 2000, anchor + 1, True, 2))
            for k, (_, lo, hi) in enumerate(ip.INTERVALS):
                delta = 10000 if k == 0 else lo + 10000
                events.append(event(f'F{ix:06}{k}', person, 20000 + ix, anchor + delta,
                                    anchor + 5000, bool((ix + k) % 3 == 0), 3 + k))
        columns = {k: np.array([q[k] for q in qrows]) for k in qrows[0]}
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'source.parquet'
            pq.write_table(pa.table(columns), source)
            records = []
            for k in range(24):
                path = root / f'panel_{k:02}.parquet'
                es = events[k::24]
                pq.write_table(pa.Table.from_pylist(es), path)
                records.append(dict(path=str(path), rows=len(es)))
            args = SimpleNamespace(memory_gb=8, workers=2)
            auth = dict(panels=records, authors=[90001, 90002])
            with patch.object(ip, 'MAIN_N', len(events)), patch.object(ip, 'PRIMARY_N', n):
                index = ip.build_index(args, auth, root / 'run', 'synthetic_interval', self.b)
                match = ip.prepare_matching(args, source, index, root / 'run', 'synthetic_interval', self.b, expected_n=n)
                output = ip.rebuild_intervals(args, match, index, root / 'run', 'synthetic_interval', self.b)
                r = pq.read_table(output).to_pydict()
                self.assertEqual(r['row_id'], list(range(n)))
                self.assertEqual(len(set(r['cell'])), 1)
                for k, (name, _, _) in enumerate(ip.INTERVALS):
                    self.assertEqual(r[name + '_reached'], [True] * n)
                    self.assertEqual(r[name + '_outcome_gid'], [f'F{ix:06}{k}' for ix in range(n)])
                    self.assertEqual(r[name + '_y'], [bool((ix+k)%3==0) for ix in range(n)])
                replay = ip.read(root / 'run/report/CHRONOLOGY_REPLAY.json')
                self.assertEqual(replay['rows'], n)
                self.assertTrue(replay['first_choice_identity_verified'])
                again = ip.rebuild_intervals(args, match, index, root / 'run', 'synthetic_interval', self.b)
                self.assertEqual(ip.sha(output), ip.sha(again))

    def test_missing_authority_fails_family_with_diagnostic(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            with self.assertRaises(RuntimeError):
                ip.run_family(SimpleNamespace(parent=root / 'missing'), {}, root / 'out')
            self.assertEqual(ip.read(root / 'out/report/FAILED.json')['status'], 'FAILED')
            self.assertFalse((root / 'out/COMPLETE.json').exists())

    def test_production_csv_authority_lookup_preserves_string_types(self):
        # Real receipt authorities are CSV, unlike most synthetic numeric dicts.
        with tempfile.TemporaryDirectory() as td:
            parent = Path(td)
            reports = parent / 'report/receipt_kind'
            reports.mkdir(parents=True)
            for name in ip.read(ip.VENDOR / 'PROVENANCE.json')['authority']:
                shutil.copy2(ip.VENDOR / name, reports / name)
            reference = ip.validate_authority(parent)
            self.assertTrue(all(isinstance(value, str) for value in reference.values()))
            self.assertEqual(reference['term'], 'matched_grant_comp')
            self.assertEqual(float(reference['coefficient']), 0.3090066357431869)
            self.assertEqual(int(reference['overlap_rows']), 9495968)

    def test_full_cem_stage_against_dense_covariance_and_support_oracle(self):
        rng = np.random.default_rng(76234)
        n = 1200
        ids = np.arange(n)
        d = rng.binomial(1, .35, n).astype(float)
        cells = ids % 8 + 1
        recipient = ids % 150
        opponent = (17 * ids + 1) % 150
        opponent[opponent == recipient] += 150
        date = ids // 30
        shared = ((recipient[:, None] == recipient) |
                  (recipient[:, None] == opponent) |
                  (opponent[:, None] == recipient) |
                  (opponent[:, None] == opponent) |
                  (date[:, None] == date))

        def oracle(y, reached):
            overlap = np.zeros(n, bool)
            mu0 = np.zeros(n)
            ratios = np.zeros(n)
            overlap_cells = 0
            for c in np.unique(cells):
                hit = reached & (cells == c)
                treated, control = hit & (d == 1), hit & (d == 0)
                if treated.any() and control.any():
                    overlap_cells += 1
                    overlap[hit] = True
                    mu0[hit] = y[control].mean()
                    ratios[hit] = treated.sum() / control.sum()
            nt = d[overlap].sum()
            beta = np.sum(d[overlap] * (y[overlap] - mu0[overlap])) / nt
            inf = np.zeros(n)
            inf[overlap] = (d[overlap] * (y[overlap] - mu0[overlap] - beta)
                + (1-d[overlap]) * ratios[overlap] * (mu0[overlap] - y[overlap])) / nt
            meta = dict(overlap_rows=int(overlap.sum()), treated_overlap=int(nt),
                        treated_total=int(d[reached].sum()), overlap_cells=overlap_cells,
                        control_weight_max=float(ratios[overlap].max()))
            return beta, inf, meta

        y = rng.binomial(1, .2 + .1 * d, n).astype(float)
        bp, bi, bm = oracle(y, np.ones(n, bool))
        bv = bi @ shared @ bi
        numeric_authority = dict(coefficient=bp*100, standard_error=float(np.sqrt(bv))*100, **bm)
        # Exercise exactly the CSV-string path used by validate_authority in a
        # real run, including coefficients, SEs, support counts and max weight.
        stream = io.StringIO()
        writer = csv.DictWriter(stream, fieldnames=list(numeric_authority))
        writer.writeheader()
        writer.writerow(numeric_authority)
        stream.seek(0)
        authority = next(csv.DictReader(stream))
        frame = dict(row_id=ids, recipient_id=recipient, opponent_id=opponent,
                     date=date, received=d.astype(bool), cell=cells, y=y.astype(bool))
        expected_points, expected_influences = [], []
        for k, (name, _, _) in enumerate(ip.INTERVALS):
            reached = rng.random(n) < (.65 + .05 * k)
            iy = rng.binomial(1, .1 + .12 * d, n).astype(float) * reached
            frame[name + '_reached'], frame[name + '_y'] = reached, iy.astype(bool)
            point, influence, _ = oracle(iy, reached)
            expected_points.append(point)
            expected_influences.append(influence)
        M = np.column_stack(expected_influences)
        expected_covariance = M.T @ shared @ M
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            path = root / 'frame.parquet'
            pq.write_table(pa.table(frame), path)
            with patch.object(ip, 'PRIMARY_N', n):
                result = ip.fit_cem(path, root, 'synthetic_fit', self.b, authority)
            np.testing.assert_allclose(result['covariance'], expected_covariance, atol=1e-15, rtol=1e-10)
            np.testing.assert_allclose([r['coefficient'] for r in result['estimates']],
                                       100*np.array(expected_points), atol=1e-12)
            np.testing.assert_allclose([r['standard_error'] for r in result['estimates']],
                                       100*np.sqrt(np.diag(expected_covariance)), atol=1e-12)
            self.assertTrue(all(r['rows'] == r['reached_exposures'] for r in result['estimates']))
            self.assertEqual(ip.read(root / 'report/CEM_REPLAY.json')['status'], 'PASSED')
            # A wrong reference must block the interval fits, not silently relabel them.
            bad = dict(authority, coefficient=str(float(authority['coefficient']) + 1))
            with self.assertRaisesRegex(RuntimeError, 'CEM REPLAY FAILED'):
                ip.fit_cem(path, root / 'bad', 'synthetic_wrong_gate', self.b, bad)

if __name__ == '__main__':
    unittest.main()

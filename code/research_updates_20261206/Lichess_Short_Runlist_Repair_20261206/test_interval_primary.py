"""Independent list/dictionary oracles for primary interval selection and CEM."""
from pathlib import Path
import sys
import unittest

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import interval_primary as m


def arrays(rows, fields, strings=()):
    return {k: np.asarray([r[k] for r in rows], dtype='U8' if k in strings else bool if k == 'y' else np.int64)
            for k in fields}


def choice_oracle(events, queries, lo, hi):
    answer = []
    for q in queries:
        eligible = [h for h in events if h['j'] == q['recipient_id']
                    and q['anchor_ms'] + lo < h['t'] <= q['anchor_ms'] + hi
                    and h['start'] > q['anchor_ms']
                    and h['i'] != q['opponent_id'] and h['gid'] != q['game_id']]
        answer.append(min(eligible, key=lambda x: (x['t'], x['ord'], x['gid'])) if eligible else None)
    return answer


def check_choices(test, events, queries, lo, hi):
    hs = sorted(events, key=lambda x: (x['j'], x['t'], x['ord'], x['gid']))
    h = arrays(hs, ['j', 'i', 't', 'start', 'ord', 'gid', 'y'], ['gid'])
    q = arrays(queries, ['row_id', 'recipient_id', 'opponent_id', 'anchor_ms', 'game_id'], ['game_id'])
    actual = m.select_first(h, q, lo, hi)
    expected = choice_oracle(events, queries, lo, hi)
    for index, chosen in enumerate(expected):
        test.assertEqual(bool(actual['reached'][index]), chosen is not None)
        test.assertEqual(bool(actual['y'][index]), bool(chosen['y']) if chosen else False)
        for dst, src in [('outcome_gid', 'gid'), ('outcome_t', 't'),
                         ('outcome_start', 'start'), ('outcome_opponent', 'i')]:
            test.assertEqual(actual[dst][index], chosen[src] if chosen else '' if src == 'gid' else -1)
    return q, actual


def cem_oracle(d, y, cells):
    groups = {}
    for k, cell in enumerate(cells): groups.setdefault(int(cell), []).append(k)
    supported = {c: ids for c, ids in groups.items() if set(d[ids]) == {0, 1}}
    treated_total = sum(int(d[ids].sum()) for ids in supported.values())
    beta = sum(float(y[k] - np.mean(y[[j for j in ids if d[j] == 0]]))
               for ids in supported.values() for k in ids if d[k] == 1) / treated_total
    influence = np.zeros(len(d))
    for ids in supported.values():
        controls = [k for k in ids if d[k] == 0]
        treated = [k for k in ids if d[k] == 1]
        mean0 = sum(y[k] for k in controls) / len(controls)
        for k in treated: influence[k] = (y[k] - mean0 - beta) / treated_total
        for k in controls: influence[k] = len(treated) / len(controls) * (mean0 - y[k]) / treated_total
    return beta, influence, supported


class PrimaryIntervalOracleTests(unittest.TestCase):
    def test_boundaries_start_anchor_repeated_exposures_and_ties(self):
        anchor = 100 * m.DAY
        def ev(gid, t, start=None, opponent=99, order=0, y=False, account=1):
            return dict(j=account, i=opponent, t=anchor+t, start=anchor+(1 if start is None else start),
                        ord=order, gid=gid, y=y)
        events = [ev('anchor', 0), ev('same', 10, opponent=10),
                  ev('oldstart', 20, start=0), ev('oldgame', 30, y=True),
                  ev('first', 40, y=True), ev('6hours', m.DAY//4),
                  # Began before interval lower bound, but after ORIGINAL anchor.
                  ev('after6', m.DAY//4+1, start=2, y=True),
                  ev('day', m.DAY), ev('week', 7*m.DAY),
                  ev('month', 30*m.DAY), ev('end90', 90*m.DAY, y=True),
                  ev('late', 90*m.DAY+1),
                  ev('tieB', 100, account=-7, order=2, y=True),
                  ev('tieA', 100, account=-7, order=2, y=False),
                  ev('tieOrig', 100, account=-7, order=1, opponent=10)]
        queries = [dict(row_id=0, recipient_id=1, opponent_id=10, anchor_ms=anchor, game_id='oldgame'),
                   dict(row_id=1, recipient_id=1, opponent_id=99, anchor_ms=anchor+15, game_id='index2'),
                   dict(row_id=2, recipient_id=-7, opponent_id=10, anchor_ms=anchor, game_id='index3'),
                   dict(row_id=3, recipient_id=999, opponent_id=10, anchor_ms=anchor, game_id='index4')]
        for _, lo, hi in [('all', 0, 90*m.DAY)] + m.INTERVALS:
            check_choices(self, events, queries, lo, hi)
        _, out = check_choices(self, events, queries, m.DAY//4, m.DAY)
        self.assertEqual(out['outcome_gid'][0], 'after6')
        _, out = check_choices(self, events, queries, 0, 90*m.DAY)
        self.assertEqual(out['outcome_gid'][0], 'first')
        self.assertEqual(out['outcome_gid'][2], 'tieA')

    def test_random_chronology_against_brute_force(self):
        rng = np.random.default_rng(41077)
        events = [dict(j=int(rng.choice([-3, 1, 7])), i=int(rng.integers(10, 13)),
                       t=int(rng.integers(0, 95))*m.DAY, start=int(rng.integers(-2, 4))*m.DAY,
                       ord=int(rng.integers(0, 8)), gid=f'g{k:06}', y=bool(rng.integers(0, 2))) for k in range(360)]
        queries = [dict(row_id=k, recipient_id=int(rng.choice([-3, 1, 7, 999])),
                        opponent_id=int(rng.integers(10, 13)), anchor_ms=int(rng.integers(0, 3))*m.DAY,
                        game_id=f'g{k:06}') for k in range(95)]
        for _, lo, hi in [('all', 0, 90*m.DAY)] + m.INTERVALS:
            check_choices(self, events, queries, lo, hi)

    def test_empty_events_and_invalid_windows(self):
        queries = [dict(row_id=0, recipient_id=7, opponent_id=10, anchor_ms=0, game_id='index')]
        q, out = check_choices(self, [], queries, 0, 90*m.DAY)
        self.assertEqual(out['outcome_t'].tolist(), [-1])
        h = arrays([], ['j','i','t','start','ord','gid','y'], ['gid'])
        for lo, hi in [(-1, 2), (1, 1), (0, 90*m.DAY+1)]:
            with self.assertRaisesRegex(RuntimeError, 'endpoints'): m.select_first(h, q, lo, hi)

    def test_rowwise_replay_rejects_every_changed_identity_field(self):
        original = dict(row_id=np.arange(2), y=np.array([True, False]), reached=np.array([True, False]),
                        outcome_gid=np.array(['abcdefgh', '']), outcome_t=np.array([20, -1]),
                        outcome_start=np.array([10, -1]), outcome_opponent=np.array([50, -1]))
        rebuilt = {k: v.copy() for k, v in original.items() if k != 'row_id'}
        self.assertTrue(m.assert_outcome_replay(original, rebuilt)['passed'])
        for key in rebuilt:
            bad = {k: v.copy() for k, v in rebuilt.items()}
            bad[key][0] = 'different' if key == 'outcome_gid' else not bad[key][0] if key in ('y','reached') else 100
            with self.assertRaisesRegex(RuntimeError, key): m.assert_outcome_replay(original, bad)

    def test_cem_points_influence_support_and_no_cap(self):
        # Cell 1 has five treated per control; support-only cells must get zero influence.
        d = np.array([1,1,1,1,1,0, 1,0,0, 1,1, 0,0], float)
        y = np.array([0,1,1,0,1,0, 0,1,0, 1,1, 0,1], float)
        cells = np.array([1]*6+[2]*3+[3]*2+[4]*2)
        beta, scores, supported = cem_oracle(d, y, cells)
        actual, influence, meta = m.matched_summary(d, y, cells)
        self.assertAlmostEqual(actual, beta, 14)
        np.testing.assert_allclose(influence, scores, atol=1e-14)
        self.assertAlmostEqual(float(influence.sum()), 0., 14)
        self.assertEqual(meta['control_weight_max'], 5.)
        self.assertFalse(meta['explicit_weight_cap'])
        self.assertEqual(meta['overlap_rows'], sum(map(len, supported.values())))
        self.assertEqual(meta['treated_overlap'], 6)
        np.testing.assert_equal(influence[9:], 0.)

    def test_interval_reweights_and_drops_newly_unsupported_cells(self):
        d = np.array([1,1,0,0, 1,1,0], float)
        y = np.array([1,0,1,0, 0,1,1], float)
        cells = np.array([1,1,1,1, 2,2,2])
        reached = np.array([1,0,1,1, 1,1,0], bool)
        baseline = m.matched_summary(d, y, cells)[2]
        beta, influence, meta = m.matched_summary(d[reached], y[reached], cells[reached])
        expected, scores, _ = cem_oracle(d[reached], y[reached], cells[reached])
        self.assertEqual(baseline['overlap_cells'], 2)
        self.assertEqual(meta['overlap_cells'], 1)
        self.assertEqual(meta['control_weight_max'], .5)
        self.assertAlmostEqual(beta, expected, 14)
        np.testing.assert_allclose(influence, scores, atol=1e-14)

    def test_cem_refuses_no_overlap(self):
        with self.assertRaisesRegex(RuntimeError, 'No CEM overlap'):
            m.matched_summary(np.array([1.,1.,0.,0.]), np.array([1.,0.,0.,1.]), np.array([1,1,2,2]))


if __name__ == '__main__': unittest.main()

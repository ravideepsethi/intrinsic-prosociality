"""Run 9 against the real frozen selector, model kernel, and paired covariance."""
from pathlib import Path
import csv
import tempfile
import unittest

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq

import iv_short as iv
import test_iv_short as fixtures


class RunNineProductionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixtures.ShortIVTests.setUpClass()

    def fixture(self, root):
        helper = fixtures.ShortIVTests()
        fitted, panel = helper.fixture(root)
        # Actual game IDs are strings. Use all 24 panel inputs as production does.
        source = pq.read_table(fitted.source).to_pydict()
        games = [f'g{k:07}' for k in range(len(source['row_id']))]
        source['game_id'] = games
        pq.write_table(pa.table(source), fitted.source)
        projected = pa.table(source).filter(pa.array(source['uniform_keep']))
        primary = root/'primary_string_ids.parquet'
        pq.write_table(projected, primary)
        fitted.primary_source = primary
        material = pq.read_table(panel).to_pydict()
        material['game_id'] = games
        material = pa.table(material)
        records = []
        chunks = np.array_split(np.arange(len(games)), 24)
        for month, rows in enumerate(chunks):
            path = root/f'panel_{month:02}.parquet'
            pq.write_table(material.take(pa.array(rows)), path)
            records.append(dict(path=str(path)))
        fitted.auth['panels'] = records
        return fitted

    def test_two_group_real_fit_and_paired_covariance_without_old_stake_fields(self):
        with tempfile.TemporaryDirectory() as td:
            f = self.fixture(Path(td))
            before = set(pq.ParquetFile(f.primary_source).schema_arrow.names)
            self.assertNotIn('pre_games_30d', before)
            self.assertNotIn('giver_cost', before)
            self.assertNotIn('recipient_benefit', before)
            iv.position_run(f)
            ids = []
            for name, predicate in [('short_position_near_equal', lambda p: p < 100),
                                    ('short_position_ahead', lambda p: p >= 100)]:
                p = f.out/'PRIVATE/model_inputs'/name/'source.parquet'
                q = pq.read_table(p).to_pydict()
                self.assertEqual(len(q['row_id']), 4800)
                self.assertTrue(all(predicate(p) for p in q['recipient_position_cp']))
                self.assertTrue(before.issubset(q))
                ids.extend(q['row_id'])
                estimates = f.results[name]['estimates']
                self.assertEqual({r['term'] for r in estimates}, {'first_stage','rf_y','rf_reached','iv_y'})
                for row in estimates:
                    self.assertEqual(row['history'], 'uniform90_gap0')
                    self.assertEqual(row['covariance'], 'shared_account_OR_exposure_date_CR0')
                    self.assertTrue(np.isfinite(row['coefficient']))
                    self.assertNotIn('recipient_position_cp', row['controls'])
                    self.assertFalse(any('stake' in term or 'giver_cost' in term for term in row['controls']))
            np.testing.assert_array_equal(np.sort(ids), np.arange(9600))
            with (f.out/'report/RUN9_POSITION_CONTRASTS.csv').open(newline='') as handle:
                contrasts = list(csv.DictReader(handle))
            self.assertEqual({r['term'] for r in contrasts}, set(iv.TERMS))
            for row in contrasts:
                self.assertEqual((int(row['left_n']), int(row['right_n'])), (4800,4800))
                self.assertTrue(np.isfinite(float(row['standard_error'])))
            definition = f.b.read(f.out/'report/RUN9_DEFINITION.json')
            self.assertEqual(definition['bands'], ['[-100,100)', '[100,infinity)'])
            self.assertFalse(definition['stakes_added'])
            self.assertFalse(definition['score_interactions'])

    def test_position_bridge_refuses_null_below_threshold_missing_and_duplicate_games(self):
        for problem in ('null', 'below', 'missing', 'duplicate'):
            with self.subTest(problem=problem), tempfile.TemporaryDirectory() as td:
                f = self.fixture(Path(td))
                path = Path(f.auth['panels'][0]['path'])
                table = pq.read_table(path)
                if problem in ('null', 'below'):
                    values = table.to_pydict()
                    values['engine_eval_cp_disconnected'][0] = None if problem == 'null' else -101.
                    table = pa.table(values)
                elif problem == 'missing':
                    table = table.slice(1)
                else:
                    table = pa.concat_tables([table, table.slice(0,1)])
                pq.write_table(table, path)
                with self.assertRaisesRegex(RuntimeError, 'preserve every primary row'):
                    iv.position_source(f.args, f.b, f.primary_source, f.auth['panels'], f.out, f.conf)


if __name__ == '__main__': unittest.main()

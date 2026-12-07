"""Offline mutation tests for the public aggregate scientific verifier.

Set SCIENTIFIC_REPORT to another release report directory if needed. No files
in that directory are changed; each mutation uses a disposable copy.
"""
from pathlib import Path
import json
import os
import shutil
import tempfile
import unittest

from scientific_verification import VerificationError, verify_report


SOURCE = Path(os.environ.get('SCIENTIFIC_REPORT',
              str(Path(__file__).resolve().parents[2] / 'results/research_updates_20261206/report')))


class ScientificVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.report = Path(self.temp.name) / 'report'
        shutil.copytree(SOURCE, self.report)

    def mutate_json(self, relative, operation):
        path = self.report / relative
        value = json.loads(path.read_text())
        operation(value)
        path.write_text(json.dumps(value))

    def test_authentic_release_passes(self):
        result = verify_report(self.report)
        self.assertEqual(result['status'], 'PASSED')
        self.assertEqual(set(result['families']), {'iv', 'interval', 'b', 'd', 'e'})

    def test_spaced_primary_sample_is_rejected(self):
        self.mutate_json('iv/PRIMARY_FRAME.json', lambda x: x.update(rows=3_103_311))
        with self.assertRaisesRegex(VerificationError, 'Primary population'):
            verify_report(self.report)

    def test_old_four_band_specification_is_rejected(self):
        self.mutate_json('iv/RUN9_DEFINITION.json', lambda x: x.update(stakes_added=True))
        with self.assertRaisesRegex(VerificationError, 'Two-group position'):
            verify_report(self.report)

    def test_interval_variance_must_reproduce_reported_se(self):
        self.mutate_json('interval/RUN10_INTERVAL_COVARIANCE.json',
                         lambda x: x['covariance'][0].__setitem__(0, x['covariance'][0][0] * 1.2))
        with self.assertRaisesRegex(VerificationError, 'marginal SE'):
            verify_report(self.report)

    def test_stale_donor_mean_is_rejected(self):
        for path in ('iv/COUNTS_OPPONENT_SCORE_HISTORY.json', 'iv/ITEM11_DONOR_SUMMARY.json'):
            self.mutate_json(path, lambda x: x.update(mean_other_decisions=61.0))
        with self.assertRaisesRegex(VerificationError, 'Mean donor history'):
            verify_report(self.report)

    def test_tenure_independent_se_substitution_is_rejected(self):
        def remove_target_covariance(value):
            matrix = value['models'][0]['covariance']
            matrix[0][1] = matrix[1][0] = 0
        self.mutate_json('d/D2_FULL_CONTROLS.json', remove_target_covariance)
        with self.assertRaisesRegex(VerificationError, 'Tenure difference uses joint covariance'):
            verify_report(self.report)

    def test_other_persistence_cohort_is_rejected(self):
        self.mutate_json('e/RESULTS.json', lambda x: x['cohort'].update(accounts=266_207))
        with self.assertRaisesRegex(VerificationError, 'Full returning persistence cohort'):
            verify_report(self.report)


if __name__ == '__main__':
    unittest.main()

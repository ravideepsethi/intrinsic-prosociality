"""Repair continuation tests; no private data, installs, or model fits."""
from pathlib import Path
import copy
import shutil
import tempfile
import unittest

import common_run as common
import repair_resume as repair


class RepairResumeTests(unittest.TestCase):
    def fixture(self, root):
        project = root / 'project'
        identity = dict(version='1.0.0', package_sha256='f' * 64,
                        parent='p' * 64, material='m' * 64,
                        inputs=[dict(path='/Volumes/fixture/source.parquet', bytes=1234, sha256='a' * 64),
                                dict(path='/Volumes/fixture/scores.parquet', bytes=2345, sha256='b' * 64)])
        old = copy.deepcopy(identity)
        old['package_sha256'] = repair.PREDECESSOR_PACKAGE_SHA
        old_conf = repair.identity_sha(old)
        run = project / repair.RUN_RELATIVE / old_conf[:16]
        common.save(run / 'config.json', old)
        for family in ('b', 'e', 'iv', 'd', 'interval'):
            out = run / 'families' / family
            common.save(out / 'report/result.json', {'family': family, 'previous_estimate': .25})
            common.seal(out, old_conf, False)
            (out / 'PRIVATE').mkdir()
            (out / 'PRIVATE/frozen-cache.dat').write_bytes(b'preserve private checkpoint')
        package = root / 'package'
        for records in repair.UNCHANGED_FILES.values():
            for name in records:
                target = package / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(Path(repair.ROOT) / name, target)
        return project, identity, run, old_conf, package

    def test_exact_authenticated_inputs_resume_and_preserve_all_original_files(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, run, old_conf, package = self.fixture(Path(td))
            original = (run / 'config.json').read_bytes()
            current_before = copy.deepcopy(identity)
            selection = repair.select_run(project, identity)
            self.assertEqual(selection['run'], run)
            self.assertTrue(selection['resumed_predecessor'])
            self.assertEqual(selection['predecessor_conf'], old_conf)
            self.assertEqual(selection['current_conf'], repair.identity_sha(identity))
            self.assertEqual(identity, current_before)
            self.assertEqual(selection['config_path'], run / 'repair-configs' / (selection['current_conf'] + '.json'))
            self.assertFalse(selection['config_path'].exists(), 'Selection must be read-only')
            for family in ('b', 'e'):
                self.assertEqual(repair.family_completion(selection, family, root=package), 'PREDECESSOR')
            for family in ('iv', 'd', 'interval'):
                self.assertIsNone(repair.family_completion(selection, family, root=package))
                self.assertEqual((run / 'families' / family / 'PRIVATE/frozen-cache.dat').read_bytes(),
                                 b'preserve private checkpoint')
            common.save(selection['config_path'], identity)
            self.assertEqual((run / 'config.json').read_bytes(), original)

    def test_any_authenticated_input_hash_path_or_size_change_prevents_old_reuse(self):
        for field, value in [('sha256', 'c' * 64), ('path', '/Volumes/other/source.parquet'), ('bytes', 999)]:
            with self.subTest(field=field), tempfile.TemporaryDirectory() as td:
                project, identity, old_run, _, package = self.fixture(Path(td))
                identity['inputs'][0][field] = value
                selection = repair.select_run(project, identity)
                self.assertFalse(selection['resumed_predecessor'])
                self.assertIsNone(selection['predecessor_conf'])
                self.assertNotEqual(selection['run'], old_run)
                self.assertIsNone(repair.family_completion(selection, 'b', root=package))

    def test_old_configuration_must_recompute_to_its_exact_identity(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, run, _, _ = self.fixture(Path(td))
            changed = common.read(run / 'config.json')
            changed['inputs'][0]['sha256'] = '0' * 64
            common.save(run / 'config.json', changed)
            before = (run / 'config.json').read_bytes()
            selection = repair.select_run(project, identity)
            self.assertFalse(selection['resumed_predecessor'])
            self.assertNotEqual(selection['run'], run)
            self.assertEqual((run / 'config.json').read_bytes(), before)

    def test_changed_entry_module_or_frozen_dependency_blocks_predecessor_family(self):
        for name in ('b_regions.py', 'vendor/b_regions/r11/design.py'):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as td:
                project, identity, _, _, package = self.fixture(Path(td))
                selection = repair.select_run(project, identity)
                with (package / name).open('ab') as handle:
                    handle.write(b'\n# changed code\n')
                self.assertIsNone(repair.family_completion(selection, 'b', root=package))
                self.assertEqual(repair.family_completion(selection, 'e', root=package), 'PREDECESSOR')

    def test_changed_environment_pins_block_both_unchanged_families(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, _, _, package = self.fixture(Path(td))
            selection = repair.select_run(project, identity)
            (package / 'requirements.txt').write_text('duckdb==0.0.0\n')
            self.assertIsNone(repair.family_completion(selection, 'b', root=package))
            self.assertIsNone(repair.family_completion(selection, 'e', root=package))

    def test_changed_report_or_predecessor_config_invalidates_completion(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, run, _, package = self.fixture(Path(td))
            selection = repair.select_run(project, identity)
            common.save(run / 'families/b/report/result.json', {'changed': True})
            self.assertIsNone(repair.family_completion(selection, 'b', root=package))
            self.assertEqual(repair.family_completion(selection, 'e', root=package), 'PREDECESSOR')
            config = common.read(run / 'config.json')
            config['parent'] = 'changed'
            common.save(run / 'config.json', config)
            self.assertIsNone(repair.family_completion(selection, 'e', root=package))

    def test_changed_families_need_current_repair_receipts_and_optional_coverage(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, run, _, package = self.fixture(Path(td))
            selection = repair.select_run(project, identity)
            for family in ('iv', 'd', 'interval'):
                self.assertIsNone(repair.family_completion(selection, family, root=package))
                common.seal(run / 'families' / family, selection['current_conf'], False)
                self.assertEqual(repair.family_completion(selection, family, root=package), 'CURRENT')
            self.assertIsNone(repair.family_completion(selection, 'iv', include_optional=True, root=package))
            common.seal(run / 'families/iv', selection['current_conf'], True)
            self.assertEqual(repair.family_completion(selection, 'iv', include_optional=True, root=package), 'CURRENT')

    def test_missing_predecessor_selects_new_run_without_creating_it(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, old_run, _, _ = self.fixture(Path(td))
            shutil.rmtree(old_run)
            selection = repair.select_run(project, identity)
            self.assertFalse(selection['resumed_predecessor'])
            self.assertEqual(selection['run'].name, repair.identity_sha(identity)[:16])
            self.assertFalse(selection['run'].exists())
            self.assertEqual(selection['config_path'], selection['run'] / 'config.json')
            self.assertIsNone(repair.family_completion(selection, 'b', root=Path(td) / 'missing'))

    def test_existing_current_repair_config_is_never_overwritten_on_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, old_run, _, _ = self.fixture(Path(td))
            shutil.rmtree(old_run)
            selection = repair.select_run(project, identity)
            common.save(selection['config_path'], {'wrong': True})
            before = selection['config_path'].read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'different or invalid configuration'):
                repair.select_run(project, identity)
            self.assertEqual(selection['config_path'].read_bytes(), before)

    def test_symlinked_old_config_or_current_code_does_not_authorize_reuse(self):
        with tempfile.TemporaryDirectory() as td:
            project, identity, run, _, package = self.fixture(Path(td))
            selection = repair.select_run(project, identity)
            code = package / 'b_regions.py'
            real_code = package / 'same_bytes.py'
            code.rename(real_code)
            code.symlink_to(real_code)
            self.assertIsNone(repair.family_completion(selection, 'b', root=package))
            config = run / 'config.json'
            real_config = run / 'same_config.json'
            config.rename(real_config)
            config.symlink_to(real_config)
            self.assertFalse(repair.select_run(project, identity)['resumed_predecessor'])


if __name__ == '__main__':
    unittest.main()

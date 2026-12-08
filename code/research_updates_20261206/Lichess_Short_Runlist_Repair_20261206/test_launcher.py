"""Portable launcher tests: no Mac data, package installation, or network calls."""
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
from contextlib import ExitStack, contextmanager
import importlib.util
import json
import hashlib
import shutil
import socket
import stat
import subprocess
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parent


def load(name, filename):
    spec = importlib.util.spec_from_file_location(name, ROOT / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


import common_run as common
import a_additions
boot = load('tested_runlist_bootstrap', 'bootstrap.py')
runner = load('tested_runlist_runner', 'run.py')
worker = load('tested_runlist_worker', 'worker.py')


class PackageAndCacheTests(unittest.TestCase):
    def bundle(self, root, extra=None):
        archive = root / 'original_primary.zip'
        payload = b'verified original bytes\n'
        import hashlib
        manifest = (hashlib.sha256(payload).hexdigest() + '  run.py\n').encode()
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr(common.PRIMARY_NAME + '/run.py', payload)
            z.writestr(common.PRIMARY_NAME + '/CHECKSUMS.sha256', manifest)
            if extra:
                extra(z)
        return archive, hashlib.sha256(manifest).hexdigest(), payload

    def test_restoration_preserves_bad_existing_copy_and_reuses_recovery(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive, manifest, payload = self.bundle(root)
            desktop = root / 'desktop'
            old = desktop / common.PRIMARY_NAME
            old.mkdir(parents=True)
            (old / 'keep.txt').write_text('user existing copy')
            with mock.patch.object(common, 'ROOT', root), \
                    mock.patch.object(common, 'PRIMARY_ZIP_SHA', common.sha(archive)), \
                    mock.patch.object(common, 'PRIMARY_MANIFEST_SHA', manifest):
                restored = common.primary_package(desktop)
                self.assertNotEqual(restored, old)
                self.assertEqual((old / 'keep.txt').read_text(), 'user existing copy')
                self.assertEqual((restored / 'run.py').read_bytes(), payload)
                self.assertEqual(common.primary_package(desktop), restored)

    def test_archive_hash_mismatch_stops_before_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            archive, manifest, _ = self.bundle(root)
            original_hash = common.sha(archive)
            with archive.open('ab') as f:
                f.write(b'changed')
            with mock.patch.object(common, 'ROOT', root), \
                    mock.patch.object(common, 'PRIMARY_ZIP_SHA', original_hash), \
                    mock.patch.object(common, 'PRIMARY_MANIFEST_SHA', manifest):
                with self.assertRaisesRegex(RuntimeError, 'archive changed'):
                    common.primary_package(root / 'desktop')
                self.assertFalse((root / 'desktop' / common.PRIMARY_NAME).exists())

    def test_archive_traversal_and_symlinks_are_rejected(self):
        def symlink(z):
            info = zipfile.ZipInfo(common.PRIMARY_NAME + '/linked')
            info.create_system = 3
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            z.writestr(info, '/tmp/outside')
        for extra in (lambda z: z.writestr('../escape', 'no'), symlink):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                archive, manifest, _ = self.bundle(root, extra)
                with mock.patch.object(common, 'ROOT', root), \
                        mock.patch.object(common, 'PRIMARY_ZIP_SHA', common.sha(archive)), \
                        mock.patch.object(common, 'PRIMARY_MANIFEST_SHA', manifest):
                    with self.assertRaisesRegex(RuntimeError, 'Invalid primary archive entry'):
                        common.primary_package(root / 'desktop')
                    self.assertFalse((root / 'escape').exists())

    def test_tree_gate_rejects_changed_payload_and_symlink(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            payload = root / 'code.py'
            payload.write_text('verified')
            (root / 'CHECKSUMS.sha256').write_text(common.sha(payload) + '  code.py\n')
            common.verify_tree(root)
            payload.write_text('changed')
            with self.assertRaisesRegex(RuntimeError, 'Package file differs'):
                common.verify_tree(root)
            payload.unlink()
            other = root / 'other.py'
            other.write_text('verified')
            payload.symlink_to(other)
            with self.assertRaisesRegex(RuntimeError, 'Symlinked payload'):
                common.verify_tree(root)

    def test_cache_hashes_identity_and_optional_upgrade(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            common.save(out / 'report/result.json', {'value': 1})
            common.seal(out, 'identity', False)
            self.assertTrue(common.completed(out, 'identity', False))
            self.assertFalse(common.completed(out, 'different', False))
            self.assertFalse(common.completed(out, 'identity', True))
            common.seal(out, 'identity', True)
            self.assertTrue(common.completed(out, 'identity', True))
            self.assertTrue(common.completed(out, 'identity', False))
            common.save(out / 'report/result.json', {'value': 2})
            self.assertFalse(common.completed(out, 'identity', True))

    def test_extra_unsealed_report_invalidates_cache(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            common.save(out / 'report/result.json', {'value': 1})
            common.seal(out, 'identity', False)
            common.save(out / 'report/unverified.json', {'stale': True})
            self.assertFalse(common.completed(out, 'identity', False))

    def test_receipt_cannot_point_outside_report(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            common.save(out / 'outside.json', {'value': 1})
            common.save(out / 'COMPLETE.json', dict(status='COMPLETE', identity='id', include_optional=False,
                        reports=[dict(name='../outside.json', sha256=common.sha(out / 'outside.json'))]))
            self.assertFalse(common.completed(out, 'id', False))


class BootstrapTests(unittest.TestCase):
    def root(self, temp):
        root = Path(temp)
        (root / 'requirements.txt').write_text('duckdb==1.3.2\n')
        desktop = root / 'desktop'
        desktop.mkdir()
        return root, desktop

    def test_verified_interpreter_needs_no_install(self):
        with tempfile.TemporaryDirectory() as td:
            root, desktop = self.root(td)
            python = desktop / 'Lichess_Primary_Python312_env/bin/python'
            with mock.patch.object(boot, 'ROOT', root), \
                    mock.patch.object(boot, 'probe', side_effect=lambda p, expected=None: Path(p) == python and expected is not None), \
                    mock.patch.object(boot.subprocess, 'run') as run:
                self.assertEqual(boot.environment(desktop), python)
                run.assert_not_called()

    def test_existing_python_creates_separate_venv_and_installs_there(self):
        with tempfile.TemporaryDirectory() as td:
            root, desktop = self.root(td)
            target = desktop / 'Lichess_Primary_Python312_env'
            python = target / 'bin/python'
            state = {'created': False, 'installed': False}
            commands = []
            def probe(p, expected=None):
                if Path(p) == python:
                    return state['installed'] if expected else state['created']
                return expected is None and Path(p) == Path(boot.sys.executable)
            def execute(command, **kwargs):
                commands.append(command)
                self.assertTrue(kwargs.get('check'))
                if 'venv' in command:
                    state['created'] = True
                if 'pip' in command:
                    state['installed'] = True
                return SimpleNamespace(returncode=0)
            with mock.patch.object(boot, 'ROOT', root), mock.patch.object(boot, 'probe', side_effect=probe), \
                    mock.patch.object(boot.subprocess, 'run', side_effect=execute), \
                    mock.patch.object(boot, 'find_conda', side_effect=AssertionError('Conda should not run')):
                self.assertEqual(boot.environment(desktop), python)
            self.assertIn('venv', commands[0])
            self.assertEqual(commands[1][0], str(python))
            self.assertIn('pip', commands[1])

    def test_conda_recovery_preserves_existing_bad_environment(self):
        with tempfile.TemporaryDirectory() as td:
            root, desktop = self.root(td)
            old = desktop / 'Lichess_Primary_Python312_env'
            old.mkdir()
            (old / 'keep.txt').write_text('unchanged')
            state = {'python': None, 'installed': False}
            commands = []
            def probe(p, expected=None):
                return Path(p) == state['python'] and (state['installed'] if expected else True)
            def execute(command, **kwargs):
                commands.append(command)
                if command[0] == '/test/conda':
                    state['python'] = Path(command[command.index('--prefix') + 1]) / 'bin/python'
                if 'pip' in command:
                    state['installed'] = True
                return SimpleNamespace(returncode=0)
            with mock.patch.object(boot, 'ROOT', root), mock.patch.object(boot, 'probe', side_effect=probe), \
                    mock.patch.object(boot.subprocess, 'run', side_effect=execute), \
                    mock.patch.object(boot, 'find_conda', return_value='/test/conda'):
                result = boot.environment(desktop)
            self.assertNotEqual(result, old / 'bin/python')
            self.assertEqual((old / 'keep.txt').read_text(), 'unchanged')
            self.assertIn('--override-channels', commands[0])
            self.assertIn('conda-forge', commands[0])
            self.assertEqual(commands[1][0], str(result))

    def test_failed_pin_validation_stops_before_analysis(self):
        with tempfile.TemporaryDirectory() as td:
            root, desktop = self.root(td)
            python = desktop / 'Lichess_Primary_Python312_env/bin/python'
            with mock.patch.object(boot, 'ROOT', root), \
                    mock.patch.object(boot, 'probe', side_effect=lambda p, expected=None: Path(p) == python and expected is None), \
                    mock.patch.object(boot.subprocess, 'run', return_value=SimpleNamespace(returncode=0)):
                with self.assertRaisesRegex(RuntimeError, 'Pinned package validation failed'):
                    boot.environment(desktop)


class DispatchTests(unittest.TestCase):
    def worker_request(self, root, family='iv'):
        args = {k: str(root / k) for k in ('project', 'parent', 'primary_package', 'result_dir')}
        args.update(workers=2, memory_gb=8, skip_position_split=False)
        common.save(root / 'auth.json', {'files': []})
        common.save(root / 'request.json', dict(family=family, arguments=args,
                    auth_path=str(root / 'auth.json'), out=str(root / 'out')))
        return root / 'request.json'

    def test_worker_catches_scientific_failure_and_restores_network_in_test(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            request = self.worker_request(root)
            def scientific(args, auth, out):
                self.assertIsInstance(args.project, Path)
                with self.assertRaisesRegex(RuntimeError, 'Network access is disabled'):
                    socket.create_connection(('example.com', 443))
                raise RuntimeError('synthetic scientific failure')
            with mock.patch.object(worker, 'verify_tree'), \
                    mock.patch.object(worker.importlib, 'import_module', return_value=SimpleNamespace(run_family=scientific)), \
                    mock.patch.object(socket, 'create_connection'), mock.patch.object(socket.socket, 'connect'):
                self.assertEqual(worker.main(request), 1)
            result = common.read(root / 'out/report/WORKER_RESULT.json')
            self.assertEqual(result['status'], 'FAILED')
            self.assertIn('synthetic scientific failure', result['error'])

    def test_dispatcher_exports_partial_and_continues_after_worker_failure(self):
        self.root_dispatch('worker_failure')

    def test_dispatcher_exports_partial_after_seal_failure(self):
        self.root_dispatch('seal_failure')

    def test_dispatcher_exports_partial_after_spawn_failure(self):
        self.root_dispatch('spawn_failure')

    def test_changed_input_discards_output_and_blocks_remaining_families(self):
        self.root_dispatch('input_change')

    def root_dispatch(self, failure):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            project, bundle, primary = root / 'project', root / 'bundle', root / 'primary'
            for p in (project, bundle, primary):
                p.mkdir()
            (bundle / 'CHECKSUMS.sha256').write_text('test manifest')
            common.save(primary / 'FRAME_AUDIT.json', {'status': 'RESOLVED'})
            records = []
            changed = {'value': False}
            if failure == 'input_change':
                records = [dict(path=str(root / 'source.parquet'), bytes=10, sha256='authenticated', signature=[1])]
            base = SimpleNamespace(PARENT='parent', MATERIAL='material', authenticate=lambda args: {'files': records},
                        b=SimpleNamespace(signature=lambda path: [2] if changed['value'] else [1]))
            args = SimpleNamespace(project=project, result_dir=root / 'results', parent=None,
                       families='b,d', skip_position_split=False,
                       preflight_only=False, workers=2, memory_gb=8)
            def invoke(command, logpath, label):
                request = common.read(command[-1])
                family = request['family']
                if family == 'b' and failure == 'spawn_failure':
                    raise OSError('synthetic launch failure')
                common.save(Path(request['out']) / 'report/scientific.json', {'family': family})
                common.save(Path(request['out']) / 'report/WORKER_RESULT.json',
                            {'status': 'FAILED' if family == 'b' and failure == 'worker_failure' else 'COMPLETE',
                             'family': family})
                if family == 'b' and failure == 'input_change':
                    changed['value'] = True
                return dict(exit_code=1 if family == 'b' and failure == 'worker_failure' else 0, seconds=.1)
            def seal(out, identity, optional):
                if Path(out).name == 'b' and failure == 'seal_failure':
                    raise RuntimeError('synthetic seal failure')
                return common.seal(out, identity, optional)
            with mock.patch.object(runner, 'ROOT', bundle), mock.patch.object(runner, 'verify_tree'), \
                    mock.patch.object(runner, 'primary_package', return_value=primary), \
                    mock.patch.object(a_additions, 'load_frozen', return_value=base), \
                    mock.patch.object(runner.shutil, 'disk_usage', return_value=SimpleNamespace(free=1000 * 2**30)), \
                    mock.patch.object(runner, 'invoke', side_effect=invoke), mock.patch.object(runner, 'seal', side_effect=seal), \
                    mock.patch.object(runner, 'reserve_prior_reports'):
                code = runner.main(args)
            self.assertEqual(code, 1)
            archives = list((root / 'results').glob('*_PARTIAL.zip'))
            self.assertEqual(len(archives), 1)
            with zipfile.ZipFile(archives[0]) as z:
                result = json.loads(z.read('report/STATUS.json'))
                self.assertEqual(result['status'], 'PARTIAL')
                self.assertEqual(result['families']['b'], 'FAILED')
                if failure == 'input_change':
                    self.assertEqual(result['families']['d'], 'BLOCKED_CHANGED_INPUT')
                    self.assertNotIn('report/b/scientific.json', z.namelist())
                    self.assertNotIn('report/d/scientific.json', z.namelist())
                    self.assertIn('report/b/DISPATCH_FAILURE.json', z.namelist())
                else:
                    self.assertEqual(result['families']['d'], 'COMPLETE')
                    self.assertIn('report/d/scientific.json', z.namelist())
                self.assertFalse(any('PRIVATE/' in name for name in z.namelist()))
            self.assertTrue(Path(str(archives[0]) + '.sha256').is_file())

    def test_aggregate_drops_stale_previously_selected_family(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            run = root / 'run'
            common.save(run / 'report/b/old.json', {'stale': True})
            common.save(run / 'families/iv/report/current.json', {'current': True})
            args = SimpleNamespace(families=['iv'], result_dir=root / 'results')
            with mock.patch.object(runner, 'ROOT', root):
                archive = runner.aggregate(run, args, {'status': 'PREFLIGHT_ONLY'})
            with zipfile.ZipFile(archive) as z:
                self.assertNotIn('report/b/old.json', z.namelist())


class ShortScopeTests(unittest.TestCase):
    """Exercise actual dispatch/receipts while replacing only data and processes."""
    def test_reserve_archives_existing_aggregate_reports_without_running_models(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            parent, prior, run = root / 'parent', root / 'prior/report', root / 'short'
            common.save(parent / 'report/old_model.json', {'coefficient': .3})
            common.save(prior / 'previous.json', {'coefficient': .4})
            common.save(parent / 'PRIVATE/player_rows.json', {'identifiers': ['private']})
            source_hash = common.sha(parent / 'report/old_model.json')
            args = SimpleNamespace(parent=parent, project=root / 'project')
            with mock.patch.object(runner, 'original_report', return_value=prior), \
                    mock.patch.object(runner, 'invoke', side_effect=AssertionError('Reserve must not run a model')):
                runner.reserve_prior_reports(run, args, None, {})
            archive = run / 'reserve/REFEREE_RESERVE.zip'
            index = common.read(run / 'report/RESERVE_INDEX.json')
            self.assertEqual(index['archive_sha256'], common.sha(archive))
            self.assertEqual(common.sha(parent / 'report/old_model.json'), source_hash)
            with zipfile.ZipFile(archive) as z:
                self.assertIn('reviewed_predecessor/old_model.json', z.namelist())
                self.assertIn('previous_primary_companions/previous.json', z.namelist())
                self.assertFalse(any('PRIVATE' in name or 'player_rows' in name for name in z.namelist()))

    def test_cli_defaults_and_removed_broad_flags(self):
        args = runner.parse_args([])
        self.assertEqual(args.families, 'iv,b,d,e,interval')
        self.assertFalse(args.skip_position_split)
        self.assertTrue(runner.parse_args(['--skip-position-split']).skip_position_split)
        for flag in ('--include-optional', '--skip-existing-iv'):
            with self.subTest(flag=flag), mock.patch('sys.stderr'), self.assertRaises(SystemExit) as caught:
                runner.parse_args([flag])
            self.assertEqual(caught.exception.code, 2)

    @contextmanager
    def session(self):
        with tempfile.TemporaryDirectory() as td, ExitStack() as stack:
            root = Path(td)
            project, bundle, primary = root / 'project', root / 'bundle', root / 'primary'
            for path in (project, bundle, primary):
                path.mkdir()
            (bundle / 'CHECKSUMS.sha256').write_text('short package fixture')
            common.save(primary / 'FRAME_AUDIT.json', {'status': 'RESOLVED'})
            base = SimpleNamespace(PARENT='parent', MATERIAL='material',
                authenticate=lambda args: {'files': []}, b=SimpleNamespace(signature=lambda path: [1]))
            calls = []
            def invoke(command, logpath, label):
                # Broad predecessor run.py must never be invoked in this package.
                self.assertEqual(Path(command[-2]).name, 'worker.py')
                request = common.read(command[-1])
                calls.append(request)
                out = Path(request['out'])
                common.save(out / 'report/scientific.json', {'family': request['family']})
                common.save(out / 'report/WORKER_RESULT.json',
                    {'status': 'COMPLETE', 'family': request['family']})
                return {'exit_code': 0, 'seconds': .01}
            for patcher in (
                mock.patch.object(runner, 'ROOT', bundle),
                mock.patch.object(runner, 'verify_tree'),
                mock.patch.object(runner, 'primary_package', return_value=primary),
                mock.patch.object(a_additions, 'load_frozen', return_value=base),
                mock.patch.object(runner.shutil, 'disk_usage', return_value=SimpleNamespace(free=1000 * 2**30)),
                mock.patch.object(runner, 'invoke', side_effect=invoke),
                mock.patch.object(runner, 'reserve_prior_reports'),
            ):
                stack.enter_context(patcher)
            def args(families='iv,b,d,e,interval', skip_position_split=False):
                return SimpleNamespace(project=project, result_dir=root / 'results', parent=None,
                    families=families, skip_position_split=skip_position_split,
                    preflight_only=False, workers=2, memory_gb=8)
            yield SimpleNamespace(root=root, args=args, calls=calls)

    def test_short_scope_contains_only_requested_families_and_no_broad_invocation(self):
        self.assertEqual(set(runner.FAMILIES), {'iv', 'b', 'd', 'e', 'interval'})
        self.assertEqual(worker.MODULES['iv'], 'iv_short')
        self.assertEqual(worker.MODULES['interval'], 'interval_primary')
        self.assertNotIn('c', worker.MODULES)
        self.assertNotIn('a', worker.MODULES)
        with self.session() as s:
            self.assertEqual(runner.main(s.args()), 0)
            self.assertEqual([r['family'] for r in s.calls], ['iv', 'b', 'd', 'e', 'interval'])
            self.assertTrue(all(not r['arguments']['skip_position_split'] for r in s.calls))

    def test_skip_position_split_is_forwarded_to_the_iv_worker(self):
        with self.session() as s:
            self.assertEqual(runner.main(s.args('iv', skip_position_split=True)), 0)
            self.assertEqual(len(s.calls), 1)
            self.assertTrue(s.calls[0]['arguments']['skip_position_split'])

    def test_verified_family_receipts_reuse_only_unchanged_reports(self):
        with self.session() as s:
            self.assertEqual(runner.main(s.args('d,e')), 0)
            self.assertEqual(len(s.calls), 2)
            self.assertEqual(runner.main(s.args('d,e')), 0)
            self.assertEqual(len(s.calls), 2, 'Verified completed families should require no process')
            damaged = Path(s.calls[0]['out']) / 'report/scientific.json'
            common.save(damaged, {'changed': True})
            self.assertEqual(runner.main(s.args('d,e')), 0)
            self.assertEqual([r['family'] for r in s.calls], ['d', 'e', 'd'])
            extra = Path(s.calls[1]['out']) / 'report/unsealed.json'
            common.save(extra, {'unverified': True})
            self.assertEqual(runner.main(s.args('d,e')), 0)
            self.assertEqual([r['family'] for r in s.calls], ['d', 'e', 'd', 'e'])

    def test_repair_continues_actual_dispatch_without_rerunning_b_or_e(self):
        import repair_resume
        with self.session() as s:
            bundle = s.root / 'bundle'
            for records in repair_resume.UNCHANGED_FILES.values():
                for name in records:
                    target = bundle / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ROOT / name, target)
            old_identity = dict(version='1.0.0',
                package_sha256=repair_resume.PREDECESSOR_PACKAGE_SHA,
                parent='parent', material='material', inputs=[])
            old_conf = repair_resume.identity_sha(old_identity)
            old_run = s.root / 'project' / repair_resume.RUN_RELATIVE / old_conf[:16]
            common.save(old_run / 'config.json', old_identity)
            original_config = (old_run / 'config.json').read_bytes()
            for family in ('b', 'e'):
                out = old_run / 'families' / family
                common.save(out / 'report/WORKER_RESULT.json', {'family': family, 'status': 'COMPLETE'})
                common.save(out / 'report/scientific.json', {'verified_predecessor': family})
                common.seal(out, old_conf, False)
            private = old_run / 'families/d/PRIVATE/already_cached.txt'
            private.parent.mkdir(parents=True, exist_ok=True)
            private.write_text('keep this cached work')
            self.assertEqual(runner.main(s.args('b,d,e')), 0)
            self.assertEqual([r['family'] for r in s.calls], ['d'])
            self.assertEqual((old_run / 'config.json').read_bytes(), original_config)
            self.assertEqual(private.read_text(), 'keep this cached work')
            state = common.read(old_run / 'report/STATUS.json')
            self.assertEqual(state['completion_origins'], {'b':'PREDECESSOR', 'd':'CURRENT', 'e':'PREDECESSOR'})
            self.assertEqual(len(list((old_run / 'repair-configs').glob('*.json'))), 1)
            self.assertEqual(runner.main(s.args('b,d,e')), 0)
            self.assertEqual([r['family'] for r in s.calls], ['d'], 'Repeat repair must reuse all three families')

    def test_skipped_position_results_cannot_satisfy_later_full_iv_request(self):
        with self.session() as s:
            self.assertEqual(runner.main(s.args('iv', skip_position_split=True)), 0)
            self.assertEqual(runner.main(s.args('iv', skip_position_split=False)), 0)
            self.assertEqual(len(s.calls), 2, 'Skipped position model cannot be reused as a complete IV family')
            self.assertEqual([r['arguments']['skip_position_split'] for r in s.calls], [True, False])

    def test_preflight_does_not_dispatch_scientific_workers(self):
        with self.session() as s:
            args = s.args()
            args.preflight_only = True
            self.assertEqual(runner.main(args), 0)
            self.assertEqual(s.calls, [])


if __name__ == '__main__':
    unittest.main()

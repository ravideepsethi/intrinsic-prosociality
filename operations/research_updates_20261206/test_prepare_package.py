#!/usr/bin/env python3
"""Small synthetic restoration tests; no private data. Expected time: <5 seconds."""
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location('prepare_package', Path(__file__).with_name('prepare_package.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class PreparationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.root = self.base / 'repo'
        self.root.mkdir()
        self.source = self.root / 'code/example.py.in'
        self.source.parent.mkdir()
        self.original = b"path = '/private/example'\n"
        self.start = self.original.decode().index('/private/example')
        self.spans = [{'start': self.start, 'end': self.start + len('/private/example'), 'token': '__PRIVATE_PATH__'}]
        public = module.public_form(self.original, self.spans)
        self.source.write_bytes(public)
        self.archive = self.base / 'source.zip'
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr('example/main.py', self.original)
            z.writestr('example/certificate.json', '{}')
        row = {'archive_member': 'example/main.py', 'path': 'code/example.py.in',
               'original_sha256': module.digest(self.original), 'original_bytes': len(self.original),
               'published_sha256': module.digest(public), 'published_bytes': len(public), 'redactions': self.spans}
        self.manifest = {'archive_root': 'example', 'archive_sha256': module.digest(self.archive.read_bytes()),
                         'files': [row], 'omitted': [{'archive_member': 'example/certificate.json',
                         'original_sha256': module.digest(b'{}'), 'original_bytes': 2}]}
        self.out = self.base / 'restored'

    def tearDown(self):
        self.tmp.cleanup()

    def test_restore_original_not_template(self):
        r = module.restore(self.archive, self.manifest, self.out, self.root)
        self.assertEqual(r['models_executed'], 0)
        self.assertEqual((self.out / 'main.py').read_bytes(), self.original)
        self.assertEqual((self.out / 'certificate.json').read_bytes(), b'{}')

    def test_existing_directory_preserved(self):
        self.out.mkdir()
        keep = self.out / 'keep'
        keep.write_text('existing')
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.out, self.root)
        self.assertEqual(keep.read_text(), 'existing')

    def test_inside_git_refused(self):
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.root / 'private', self.root)

    def test_symlink_into_git_refused(self):
        link = self.base / 'link'
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, link / 'private', self.root)

    def test_dangling_destination_refused(self):
        self.out.symlink_to(self.base / 'missing')
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.out, self.root)

    def test_corrupt_archive_refused(self):
        self.archive.write_bytes(self.archive.read_bytes() + b'changed')
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.out, self.root)
        self.assertFalse(self.out.exists())

    def test_changed_public_source_refused(self):
        self.source.write_text('changed')
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.out, self.root)

    def test_false_projection_refused_even_with_updated_hash(self):
        data = b'changed algorithm\n'
        self.source.write_bytes(data)
        self.manifest['files'][0].update(published_bytes=len(data), published_sha256=module.digest(data))
        with self.assertRaises(ValueError):
            module.restore(self.archive, self.manifest, self.out, self.root)

    def test_unsafe_and_duplicate_members_refused(self):
        for name in ['../escape', '/absolute', 'C:/drive', 'dir\\escape', 'example/main.py']:
            with self.subTest(name=name):
                p = self.base / 'unsafe.zip'
                with zipfile.ZipFile(p, 'w') as z:
                    z.writestr('example/main.py', self.original)
                    z.writestr(name, 'bad')
                m = dict(self.manifest, archive_sha256=module.digest(p.read_bytes()))
                with self.assertRaises(ValueError):
                    module.restore(p, m, self.out, self.root)
                self.assertFalse(self.out.exists())

    def test_unicode_character_offsets(self):
        data = 'π path=hidden'.encode()
        self.assertEqual(module.public_form(data, [{'start': 7, 'end': 13, 'token': 'X'}]), 'π path=X'.encode())


if __name__ == '__main__':
    unittest.main()

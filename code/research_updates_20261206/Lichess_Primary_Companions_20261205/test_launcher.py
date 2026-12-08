import json, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
import run

class AuthenticationTests(unittest.TestCase):
    def test_stage_bytes_and_producer_are_enforced(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/'source.parquet';p.write_bytes(b'fixture')
            receipt={'config_sha256':run.PARENT,'files':[{'path':p.name,'bytes':p.stat().st_size,'sha256':run.b.sha(p)}]}
            (p.parent/'_DONE.json').write_text(json.dumps(receipt))
            self.assertEqual(run.stage_record(p)['sha256'],run.b.sha(p))
            p.write_bytes(b'changed')
            with self.assertRaisesRegex(RuntimeError,'checksum'):run.stage_record(p)
            p.write_bytes(b'fixture');receipt['config_sha256']='wrong-parent'
            (p.parent/'_DONE.json').write_text(json.dumps(receipt))
            with self.assertRaisesRegex(RuntimeError,'producer'):run.stage_record(p)

    def test_package_manifest_rejects_changed_file_and_path_escape(self):
        with tempfile.TemporaryDirectory() as root:
            d=Path(root);p=d/'module.py';p.write_text('original')
            (d/'CHECKSUMS.sha256').write_text(run.b.sha(p)+'  module.py\n')
            with patch.object(run,'ROOT',d):
                run.verify_package();p.write_text('changed')
                with self.assertRaises(RuntimeError):run.verify_package()
                (d/'CHECKSUMS.sha256').write_text('0'*64+'  ../outside.py\n')
                with self.assertRaises(RuntimeError):run.verify_package()

if __name__=='__main__':unittest.main()

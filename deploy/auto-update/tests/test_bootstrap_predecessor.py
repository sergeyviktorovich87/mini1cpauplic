"""Static exact alpha20 verifier-pin regression; no actual root / Docker."""
import hashlib,importlib.util,pathlib,unittest
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location("migration_bootstrap_test",ROOT/"bootstrap-reviewed-migration.py")
b=importlib.util.module_from_spec(spec);spec.loader.exec_module(b)

class BootstrapTests(unittest.TestCase):
    def setUp(self):
        self.helper=b"REVIEWED_ALPHA=20\n"
        self.helper_sha=hashlib.sha256(self.helper).hexdigest()
        self.manifest=(self.helper_sha+"  deploy/auto-update/updater.py\n").encode()
        self.manifest_sha=hashlib.sha256(self.manifest).hexdigest()
        self.pins=patch.multiple(b,PREDECESSOR_MANIFEST_SHA=self.manifest_sha,PREDECESSOR_HELPER_SHA=self.helper_sha)
        self.pins.start()
    def tearDown(self):self.pins.stop()
    def load(self,helper=None,manifest=None,label=None):
        def read(path,*args):
            if path==b.RUNTIME:return self.helper if helper is None else helper
            if path==b.APP/".env":return b"MINI_IMAGE=mini1c:0.1.1-alpha20\n"
            return self.manifest if manifest is None else manifest
        with patch.object(b,"root_directory"),patch.object(b,"private_runtime"),patch.object(b,"trusted_bytes",side_effect=read) as rd,patch.object(b.subprocess,"check_output",side_effect=[("mini1c:0.1.1-alpha20 sha256:"+"a"*64+" true healthy").encode(),(self.manifest_sha if label is None else label).encode()]):
            mod,data=b.load_verified_predecessor()
            self.assertEqual(len([c for c in rd.call_args_list if c.args[0]==b.RUNTIME]),1)
            return mod,data
    def test_exact_reviewed_bytes_only(self):
        module,captured=self.load()
        self.assertEqual(module.REVIEWED_ALPHA,20);self.assertEqual(captured,self.helper)
        self.assertEqual(module.__name__,"old_verified_updater")
    def test_modified_helper_denied_before_any_execution(self):
        with patch.object(b,"exec",create=True) as execution:
            with self.assertRaisesRegex(RuntimeError,"ALPHA20_INSTALLED_UPDATER_BYTES_MISMATCH"):
                self.load(helper=b"raise RuntimeError('unreviewed execution')\n")
            execution.assert_not_called()
    def test_manifest_and_running_label_mismatch_deny_before_execution(self):
        with patch.object(b,"exec",create=True) as execution:
            with self.assertRaisesRegex(RuntimeError,"ALPHA20_INSTALLED_MANIFEST_NOT_PINNED"):
                self.load(manifest=self.manifest+b"bad")
            with self.assertRaisesRegex(RuntimeError,"ALPHA20_RUNNING_IMAGE_MANIFEST_NOT_PINNED"):
                self.load(label="0"*64)
            execution.assert_not_called()

if __name__=="__main__":unittest.main()

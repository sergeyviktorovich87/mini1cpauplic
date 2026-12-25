"""Independent, local Git fixture tests for automatic-release metadata."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from metadata import resolve, version_from_commit


class MetadataTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        os.chdir(self.tmp.name)
        self.git("init", "-q")
        self.git("config", "user.name", "Synthetic Fixture")
        self.git("config", "user.email", "fixture@example.invalid")
        Path("ledger").mkdir()
        Path("deploy").mkdir()
        self.initial = self.commit("0.1.1-alpha18")

    def git(self, *args):
        return subprocess.check_output(["git", *args], stderr=subprocess.DEVNULL).decode().strip()

    def commit(self, version, installer=None, extra_health=False):
        text = f'def healthz():\n    return {{"status":"ok","service":"Mini1C","version":"{version}"}}\n'
        if extra_health:
            text += 'x={"status":"ok","service":"Mini1C","version":"0.1.1-alpha7"}\n'
        Path("ledger/views.py").write_text(text)
        Path("deploy/update-pilot.sh").write_text(f'target={installer or version}\n')
        self.git("add", ".")
        self.git("commit", "-q", "--allow-empty", "-m", "synthetic release")
        return self.git("rev-parse", "HEAD")

    def auto(self, head, before=None):
        return resolve("push", head, before or self.initial, "")

    def test_immediate_next(self):
        next_sha = self.commit("0.1.1-alpha19")
        self.assertEqual(self.auto(next_sha), {
            "release": "true", "version": "0.1.1-alpha19", "previous_version": "0.1.1-alpha18",
            "previous_sha": self.initial, "reviewed_sha": next_sha,
        })

    def test_no_version_no_release(self):
        self.assertEqual(self.auto(self.commit("0.1.1-alpha18")), {"release": "false"})

    def test_gap_downgrade_and_series_transition(self):
        for version in ("0.1.1-alpha20", "0.1.1-alpha17", "0.1.2-alpha19"):
            with self.subTest(version=version):
                self.git("reset", "--hard", self.initial)
                with self.assertRaises(ValueError):
                    self.auto(self.commit(version))

    def test_mismatch_and_duplicate_health(self):
        with self.assertRaises(ValueError):
            self.auto(self.commit("0.1.1-alpha19", installer="0.1.1-alpha20"))
        self.git("reset", "--hard", self.initial)
        with self.assertRaises(ValueError):
            self.auto(self.commit("0.1.1-alpha19", extra_health=True))

    def test_nonparent_and_wrong_checkout(self):
        self.commit("0.1.1-alpha18")
        head = self.commit("0.1.1-alpha19")
        with self.assertRaises(ValueError):
            self.auto(head)
        with self.assertRaises(ValueError):
            self.auto(self.initial)

    def test_malformed_version_or_before(self):
        head = self.commit("0.1.1-alpha019")
        with self.assertRaises(ValueError):
            self.auto(head)
        with self.assertRaises(ValueError):
            self.auto(head, "0"*40)
        with self.assertRaises(ValueError):
            self.auto(head, "abc\nrelease=true")

    def test_manual_dispatch_exact(self):
        head = self.commit("0.1.1-alpha19")
        self.assertEqual(resolve("workflow_dispatch", head, "", self.initial, head,
                                 "0.1.1-alpha19", "0.1.1-alpha18")["release"], "true")
        for bad in ("0.1.1-alpha20", "0.1.1-alpha19\nrelease=true"):
            with self.assertRaises(ValueError):
                resolve("workflow_dispatch", head, "", self.initial, head, bad, "0.1.1-alpha18")
        with self.assertRaises(ValueError):
            resolve("workflow_dispatch", head, "", self.initial, self.initial,
                    "0.1.1-alpha19", "0.1.1-alpha18")
        with self.assertRaises(ValueError):
            resolve("pull_request", head, self.initial, "")


if __name__ == "__main__":
    unittest.main()

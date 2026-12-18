"""Tests for SHA-256 backups, reversible auto-update shutdown, automatic rollback on verify failure, and restore."""

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from armath_repo_guard.backup import BackupManager
from armath_repo_guard.cli import execute_apply
from armath_repo_guard.probe import ProbeResult


def _build_fake_ubuntu_root(root):
    os.makedirs(os.path.join(root, "etc", "apt", "sources.list.d"))
    os.makedirs(os.path.join(root, "etc", "apt", "apt.conf.d"))
    os.makedirs(os.path.join(root, "etc", "update-manager"))
    with open(os.path.join(root, "etc", "os-release"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('ID=ubuntu\nVERSION_ID="18.04"\nVERSION_CODENAME=bionic\nPRETTY_NAME="Ubuntu 18.04.3 LTS"\n')
    with open(os.path.join(root, "etc", "apt", "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            "deb http://archive.ubuntu.com/ubuntu bionic main universe\n"
            "deb http://archive.canonical.com/ubuntu bionic partner\n"
        )
    with open(os.path.join(root, "etc", "update-manager", "release-upgrades"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("[DEFAULT]\nPrompt=lts\n")


def _fake_ubuntu_probe(url, suite, timeout=5.0, ipv4_only=True):
    if "archive.canonical.com" in url:
        return ProbeResult(url, suite, "timeout", error="Timed out after 5s")
    return ProbeResult(url, suite, "http_200", http_code=200, codename="bionic", architectures=["amd64", "i386"])


class TestBackupRollbackAndAutoupdate(unittest.TestCase):
    def test_apply_creates_backup_disables_autoupdate_and_restores_byte_for_byte(self):
        with tempfile.TemporaryDirectory() as tmp:
            _build_fake_ubuntu_root(tmp)
            src_path = os.path.join(tmp, "etc", "apt", "sources.list")
            rel_path = os.path.join(tmp, "etc", "update-manager", "release-upgrades")
            with open(src_path, "r", encoding="utf-8") as fh:
                orig_sources = fh.read()
            with open(rel_path, "r", encoding="utf-8") as fh:
                orig_release = fh.read()

            res = execute_apply(
                root_dir=tmp,
                probe_fn=_fake_ubuntu_probe,
                apt_verify_fn=lambda: (0, "Hit:1 http://archive.ubuntu.com/ubuntu bionic InRelease\n"),
            )
            self.assertTrue(res["ok"], res.get("error"))
            self.assertFalse(res["rolled_back"])

            # Verify canonical partner commented out, active bionic preserved
            with open(src_path, "r", encoding="utf-8") as fh:
                new_sources = fh.read()
            self.assertIn("deb http://archive.ubuntu.com/ubuntu bionic main universe", new_sources)
            self.assertIn("# [armath-repo-guard: disabled retired unreachable Canonical Partner repo]", new_sources)

            # Verify auto-update drop-in and Prompt=never created
            no_auto = os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-no-autoupdate")
            tuning = os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-apt-tuning")
            self.assertTrue(os.path.isfile(no_auto))
            self.assertTrue(os.path.isfile(tuning))
            with open(rel_path, "r", encoding="utf-8") as fh:
                self.assertIn("Prompt=never", fh.read())

            # Now test 1-command restore -> exact original files restored & newly created drop-ins removed!
            bm = BackupManager(root_dir=tmp)
            restored = bm.restore_backup()
            self.assertEqual(restored["backup_id"], res["backup_id"])
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_sources)
            with open(rel_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_release)
            self.assertFalse(os.path.isfile(no_auto))
            self.assertFalse(os.path.isfile(tuning))

    def test_automatic_rollback_when_verification_apt_update_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            _build_fake_ubuntu_root(tmp)
            src_path = os.path.join(tmp, "etc", "apt", "sources.list")
            with open(src_path, "r", encoding="utf-8") as fh:
                orig_sources = fh.read()

            # Simulate post-apply `apt-get update` returning a fatal exit code 100!
            res = execute_apply(
                root_dir=tmp,
                probe_fn=_fake_ubuntu_probe,
                apt_verify_fn=lambda: (100, "E: Some unexpected fatal repository error occurred.\n"),
            )
            self.assertFalse(res["ok"])
            self.assertTrue(res["rolled_back"])
            self.assertIn("AUTOMATICALLY ROLLED BACK", res["error"])

            # System is automatically back to exact original state!
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_sources)
            self.assertFalse(
                os.path.isfile(os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-no-autoupdate"))
            )


if __name__ == "__main__":
    unittest.main()

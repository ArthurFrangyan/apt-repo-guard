"""Tests for SHA-256 backups, Ubuntu-only shutdown-update blocker, automatic rollback, and restore."""

import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from armath_repo_guard.autoupdate import DCONF_DB_REL, POLKIT_PKLA_REL, POLKIT_RULES_REL
from armath_repo_guard.backup import BackupManager
from armath_repo_guard.cli import execute_apply
from armath_repo_guard.probe import ProbeResult


def _build_fake_ubuntu_root(root):
    os.makedirs(os.path.join(root, "etc", "apt", "sources.list.d"))
    os.makedirs(os.path.join(root, "etc", "apt", "apt.conf.d"))
    os.makedirs(os.path.join(root, "etc", "update-manager"))
    os.makedirs(os.path.join(root, "var", "lib", "PackageKit"))
    with open(os.path.join(root, "etc", "os-release"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('ID=ubuntu\nVERSION_ID="18.04"\nVERSION_CODENAME=bionic\nPRETTY_NAME="Ubuntu 18.04.3 LTS"\n')
    with open(os.path.join(root, "etc", "apt", "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(
            "deb http://archive.ubuntu.com/ubuntu bionic main universe\n"
            "deb http://archive.canonical.com/ubuntu bionic partner\n"
        )
    with open(os.path.join(root, "etc", "update-manager", "release-upgrades"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("[DEFAULT]\nPrompt=lts\n")
    # Simulate stuck offline update files that trigger Ubuntu's failing shutdown update loop!
    with open(os.path.join(root, "system-update"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("staged\n")
    with open(os.path.join(root, "var", "lib", "PackageKit", "prepared-update"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("stuck\n")


def _fake_ubuntu_probe(url, suite, timeout=5.0, ipv4_only=True):
    if "archive.canonical.com" in url:
        return ProbeResult(url, suite, "timeout", error="Timed out after 5s")
    return ProbeResult(url, suite, "http_200", http_code=200, codename="bionic", architectures=["amd64", "i386"])


class TestBackupRollbackAndAutoupdate(unittest.TestCase):
    def test_ubuntu_apply_clears_stuck_shutdown_updates_blocks_polkit_dconf_and_restores(self):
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

            # 1. Verify canonical partner commented out, active bionic preserved
            with open(src_path, "r", encoding="utf-8") as fh:
                new_sources = fh.read()
            self.assertIn("deb http://archive.ubuntu.com/ubuntu bionic main universe", new_sources)
            self.assertIn("# [armath-repo-guard: disabled retired unreachable Canonical Partner repo]", new_sources)

            # 2. Verify stuck shutdown update markers were cleared!
            self.assertFalse(os.path.exists(os.path.join(tmp, "system-update")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "var", "lib", "PackageKit", "prepared-update")))

            # 3. Verify InstallOnShutdown=false, Polkit .pkla & .rules, GNOME dconf, and Prompt=never created!
            no_auto = os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-no-autoupdate")
            pkla = os.path.join(tmp, POLKIT_PKLA_REL)
            rules = os.path.join(tmp, POLKIT_RULES_REL)
            dconf = os.path.join(tmp, DCONF_DB_REL)
            tuning = os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-apt-tuning")
            with open(no_auto, "r", encoding="utf-8") as fh:
                self.assertIn('Unattended-Upgrade::InstallOnShutdown "false";', fh.read())
            self.assertTrue(os.path.isfile(pkla))
            self.assertTrue(os.path.isfile(rules))
            self.assertTrue(os.path.isfile(dconf))
            with open(rel_path, "r", encoding="utf-8") as fh:
                self.assertIn("Prompt=never", fh.read())

            # 4. 1-command restore returns original sources & removes all created drop-ins cleanly!
            bm = BackupManager(root_dir=tmp)
            restored = bm.restore_backup()
            self.assertEqual(restored["backup_id"], res["backup_id"])
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_sources)
            with open(rel_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_release)
            for created in (no_auto, pkla, rules, dconf, tuning):
                self.assertFalse(os.path.isfile(created), "Expected removed on restore: {}".format(created))

    def test_raspbian_apply_fixes_repos_without_touching_autoupdate_by_default(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "etc", "apt", "sources.list.d"))
            os.makedirs(os.path.join(tmp, "etc", "apt", "apt.conf.d"))
            with open(os.path.join(tmp, "etc", "os-release"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write('ID=raspbian\nVERSION_ID="10"\nVERSION_CODENAME=buster\nPRETTY_NAME="Raspbian 10"\n')
            with open(os.path.join(tmp, "etc", "apt", "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb http://raspbian.raspberrypi.org/raspbian/ buster main\n")

            def fake_pi_probe(url, suite, timeout=5.0, ipv4_only=True):
                if "legacy.raspbian.org" in url:
                    return ProbeResult(url, suite, "http_200", http_code=200, codename="buster", architectures=["armhf"])
                return ProbeResult(url, suite, "http_404", http_code=404, error="404 Not Found")

            res = execute_apply(
                root_dir=tmp,
                probe_fn=fake_pi_probe,
                apt_verify_fn=lambda: (0, "Hit:1 http://legacy.raspbian.org/raspbian buster InRelease\n"),
            )
            self.assertTrue(res["ok"], res.get("error"))
            with open(os.path.join(tmp, "etc", "apt", "sources.list"), "r", encoding="utf-8") as fh:
                self.assertIn("http://legacy.raspbian.org/raspbian/", fh.read())
            # Ubuntu-only auto-update / Polkit shutdown blockers were NOT written on Raspbian!
            self.assertFalse(os.path.isfile(os.path.join(tmp, "etc", "apt", "apt.conf.d", "99-armath-no-autoupdate")))
            self.assertFalse(os.path.isfile(os.path.join(tmp, POLKIT_PKLA_REL)))
            self.assertTrue(any("Ubuntu-only" in n for n in res["notes"]))

    def test_automatic_rollback_when_verification_apt_update_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            _build_fake_ubuntu_root(tmp)
            src_path = os.path.join(tmp, "etc", "apt", "sources.list")
            with open(src_path, "r", encoding="utf-8") as fh:
                orig_sources = fh.read()

            res = execute_apply(
                root_dir=tmp,
                probe_fn=_fake_ubuntu_probe,
                apt_verify_fn=lambda: (100, "E: Some unexpected fatal repository error occurred.\n"),
            )
            self.assertFalse(res["ok"])
            self.assertTrue(res["rolled_back"])
            self.assertIn("AUTOMATICALLY ROLLED BACK", res["error"])
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_sources)
            self.assertFalse(os.path.isfile(os.path.join(tmp, POLKIT_PKLA_REL)))


if __name__ == "__main__":
    unittest.main()

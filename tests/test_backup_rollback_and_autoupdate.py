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
from armath_repo_guard.cli import execute_apply, execute_uninstall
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
            # Unsealed failed Run #1 baseline was cleanly discarded
            self.assertFalse(os.path.isdir(os.path.join(tmp, "var", "backups", "armath-repo-guard", "baseline")))

    def test_twice_and_thrice_apply_never_overwrites_or_loses_original_baseline(self):
        with tempfile.TemporaryDirectory() as tmp:
            _build_fake_ubuntu_root(tmp)
            apt_dir = os.path.join(tmp, "etc", "apt")
            src_path = os.path.join(apt_dir, "sources.list")
            ppa_path = os.path.join(apt_dir, "sources.list.d", "old-ppa.list")
            manual_bak = os.path.join(apt_dir, "sources.list.bak")
            rel_path = os.path.join(tmp, "etc", "update-manager", "release-upgrades")

            with open(ppa_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb http://dead-ppa.example.com/ubuntu bionic main\n")
            with open(manual_bak, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("# manual pre-existing backup\n")

            with open(src_path, "r", encoding="utf-8") as fh:
                orig_sources = fh.read()
            with open(ppa_path, "r", encoding="utf-8") as fh:
                orig_ppa = fh.read()
            with open(rel_path, "r", encoding="utf-8") as fh:
                orig_release = fh.read()

            def probe_with_ppa(url, suite, timeout=5.0, ipv4_only=True):
                if "dead-ppa.example.com" in url:
                    return ProbeResult(url, suite, "http_404", http_code=404, error="404 Not Found")
                return _fake_ubuntu_probe(url, suite, timeout=timeout, ipv4_only=ipv4_only)

            # Run #1: fixes sources.list + disables Ubuntu shutdown updates -> seals immutable `baseline`
            r1 = execute_apply(root_dir=tmp, probe_fn=probe_with_ppa, apt_verify_fn=lambda: (0, "OK\n"))
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["backup_id"], "baseline")
            bm = BackupManager(root_dir=tmp)
            self.assertTrue(bm.has_sealed_baseline())
            self.assertEqual(len(bm.list_backups()), 1)
            # Pre-existing manual sources.list.bak was also archived inside baseline!
            self.assertTrue(
                os.path.isfile(
                    os.path.join(tmp, "var", "backups", "armath-repo-guard", "baseline", "preexisting_baks", "etc", "apt", "sources.list.bak")
                )
            )

            # Run #2 ("twice installation" with same flags): detects already converged & skips duplicate backup!
            r2 = execute_apply(root_dir=tmp, probe_fn=probe_with_ppa, apt_verify_fn=lambda: (0, "OK\n"))
            self.assertTrue(r2["ok"])
            self.assertTrue(r2["already_converged"])
            self.assertEqual(len(bm.list_backups()), 1)

            # Run #3 (with --disable-dead-ppas): modifies old-ppa.list, saves a separate step backup, leaves baseline UNTOUCHED!
            r3 = execute_apply(
                root_dir=tmp,
                disable_dead_ppas=True,
                probe_fn=probe_with_ppa,
                apt_verify_fn=lambda: (0, "OK\n"),
            )
            self.assertTrue(r3["ok"])
            self.assertFalse(r3["already_converged"])
            self.assertNotEqual(r3["backup_id"], "baseline")
            self.assertEqual(len(bm.list_backups()), 2)
            with open(ppa_path, "r", encoding="utf-8") as fh:
                self.assertIn("disabled HTTP 404 third-party repo", fh.read())

            # Default `restore` (no backup_id) MUST restore TRUE ORIGINAL pre-Run-#1 state (both sources.list AND old-ppa.list!)
            restored = bm.restore_backup()
            self.assertEqual(restored["backup_id"], "baseline")
            self.assertTrue(restored["archived_as"].startswith("restored-baseline-"))
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_sources)
            with open(ppa_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_ppa)
            with open(rel_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig_release)
            # Original drop-ins all removed cleanly & archived baseline still exists on disk (never deleted!)
            self.assertFalse(os.path.isfile(os.path.join(tmp, POLKIT_PKLA_REL)))
            self.assertTrue(os.path.isdir(os.path.join(tmp, "var", "backups", "armath-repo-guard", restored["archived_as"])))

    def test_uninstall_restores_removes_compiled_dconf_empty_dirs_cli_and_optional_backups(self):
        with tempfile.TemporaryDirectory() as tmp:
            _build_fake_ubuntu_root(tmp)
            # Simulate installed CLI files in /opt and /usr/local/bin + compiled dconf binary
            opt_dir = os.path.join(tmp, "opt", "armath-repo-guard")
            bin_dir = os.path.join(tmp, "usr", "local", "bin")
            os.makedirs(opt_dir)
            os.makedirs(bin_dir)
            with open(os.path.join(opt_dir, "VERSION"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("0.1.3\n")
            with open(os.path.join(bin_dir, "armath-repo-guard"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("#!/bin/sh\n")

            res = execute_apply(root_dir=tmp, probe_fn=_fake_ubuntu_probe, apt_verify_fn=lambda: (0, "OK\n"))
            self.assertTrue(res["ok"])
            # Simulate binary /etc/dconf/db/local generated by `dconf update`
            compiled_dconf = os.path.join(tmp, "etc", "dconf", "db", "local")
            with open(compiled_dconf, "wb") as fh:
                fh.write(b"fake-compiled-dconf")

            un = execute_uninstall(root_dir=tmp, purge_backups=True)
            self.assertTrue(un["ok"])
            # Zero leftovers: compiled dconf, empty dconf/polkit dirs, /opt, /usr/local/bin, and purged backups all gone!
            self.assertFalse(os.path.exists(compiled_dconf))
            self.assertFalse(os.path.exists(os.path.join(tmp, "etc", "dconf")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "etc", "polkit-1")))
            self.assertFalse(os.path.exists(opt_dir))
            self.assertFalse(os.path.exists(os.path.join(bin_dir, "armath-repo-guard")))
            self.assertFalse(os.path.exists(os.path.join(tmp, "var", "backups", "armath-repo-guard")))


if __name__ == "__main__":
    unittest.main()

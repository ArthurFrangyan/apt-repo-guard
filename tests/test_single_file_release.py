"""Single-file release: reproducible build, run-from-memory, CRLF tolerance, integrity check, install-cli & uninstall."""

import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

_spec = importlib.util.spec_from_file_location("apt_repo_guard_build_script", os.path.join(REPO_ROOT, "scripts", "build.py"))
build_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_script)  # type: ignore

from apt_repo_guard.cli import main  # noqa: E402
from apt_repo_guard.i18n import DEFAULT_LANG, STRINGS, SUPPORTED_LANGS, load_saved_lang, save_lang  # noqa: E402
from apt_repo_guard.tui import EXIT_USAGE  # noqa: E402

APP = "apt-repo-guard"
DESKTOP_PREFIX = "APT-Repo-Guard"
with open(os.path.join(REPO_ROOT, "VERSION"), "r", encoding="utf-8") as _fh:
    VERSION = _fh.read().strip()


def _run(args, cwd=None):
    proc = subprocess.run(
        [sys.executable, "-B"] + args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        timeout=120,
        cwd=cwd,
    )
    return proc.returncode, proc.stdout, proc.stderr


class TestSingleFileRelease(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._tmp = tempfile.TemporaryDirectory()
        cls.bundle = build_script.build(out_base=cls._tmp.name, build_id=VERSION + "+test", verify=True, quiet=True)

    @classmethod
    def tearDownClass(cls):
        cls._tmp.cleanup()

    def test_build_is_one_ascii_lf_file_and_reproducible(self):
        out_dir = os.path.dirname(self.bundle)
        expected_files = sorted(
            [
                "{}-v{}.sh".format(APP, VERSION),
                "{}-v{}.desktop".format(DESKTOP_PREFIX, VERSION),
                "{}_{}_all.deb".format(APP, VERSION),
            ]
        )
        self.assertEqual(sorted(os.listdir(out_dir)), expected_files)
        self.assertEqual(os.path.basename(out_dir), "v" + VERSION)
        with open(self.bundle, "rb") as fh:
            raw = fh.read()
        raw.decode("ascii")
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.startswith(b"#!/usr/bin/env python3\n''''command -v python3"))
        self.assertIn("SINGLE-FILE-BUNDLE app={} version={} build={}+test".format(APP, VERSION, VERSION).encode("ascii"), raw[:4096])

        # Verify single-file .desktop GUI bundle (INI-valid byte 0, EN/RU/HY, self-test passes)
        desk_path = os.path.join(out_dir, "{}-v{}.desktop".format(DESKTOP_PREFIX, VERSION))
        with open(desk_path, "rb") as fh:
            desk_raw = fh.read()
        self.assertNotIn(b"\r", desk_raw)
        self.assertTrue(desk_raw.startswith(b"[Desktop Entry]\n"))
        desk_txt = desk_raw.decode("utf-8")
        for marker in ("Name=", "Name[ru]=", "Name[hy]=", "Comment=", "Comment[ru]=", "Comment[hy]=", "#__PAYLOAD_BEGIN__", "#__PAYLOAD_END__"):
            self.assertIn(marker, desk_txt)
        code = build_script._extract_desktop_exec_code(desk_path)
        rc_d, out_d, err_d = _run(["-c", code, desk_path, "--self-test"])
        self.assertEqual(rc_d, 0, err_d)
        self.assertIn("langs=en,ru,hy", out_d)

        # Verify native Debian/Ubuntu .deb package (zero trust prompts on Ubuntu & Pi OS)
        deb_path = os.path.join(out_dir, "{}_{}_all.deb".format(APP, VERSION))
        build_script.verify_deb_archive(deb_path, APP, VERSION)
        with open(deb_path, "rb") as fh:
            deb_raw = fh.read()

        with tempfile.TemporaryDirectory() as tmp2:
            again = build_script.build(out_base=tmp2, build_id=VERSION + "+test", verify=False, quiet=True)
            with open(again, "rb") as fh:
                self.assertEqual(fh.read(), raw, "Same source + same build id must give byte-identical output")
            with open(os.path.join(os.path.dirname(again), "{}_{}_all.deb".format(APP, VERSION)), "rb") as fh:
                self.assertEqual(fh.read(), deb_raw, ".deb build must be byte-identical reproducible")

    def test_runs_from_memory_without_writing_bytecode_or_temp_files(self):
        with tempfile.TemporaryDirectory() as cwd:
            rc, out, _ = _run([self.bundle, "--version"], cwd=cwd)
            self.assertEqual((rc, out.strip()), (0, "{} {}".format(APP, VERSION)))
            rc_c, out_c, _ = _run([self.bundle, "completion", "bash"], cwd=cwd)
            self.assertEqual(rc_c, 0)
            self.assertIn("install-cli", out_c)
            self.assertEqual(os.listdir(cwd), [])
        leftovers = [d for d, _, _ in os.walk(os.path.dirname(self.bundle)) if d.endswith("__pycache__")]
        self.assertEqual(leftovers, [])

    def test_crlf_damaged_copy_still_runs_and_tampered_copy_is_refused(self):
        with open(self.bundle, "rb") as fh:
            raw = fh.read()
        with tempfile.TemporaryDirectory() as tmp:
            crlf = os.path.join(tmp, "crlf.sh")
            with open(crlf, "wb") as fh:
                fh.write(raw.replace(b"\n", b"\r\n"))
            rc, out, _ = _run([crlf, "--version"])
            self.assertEqual((rc, out.strip()), (0, "{} {}".format(APP, VERSION)))

            lines = raw.split(b"\n")
            idx = lines.index(b"PAYLOAD = '''") + 3
            lines[idx] = lines[idx][:-4] + (b"AAAA" if not lines[idx].endswith(b"AAAA") else b"BBBB")
            bad = os.path.join(tmp, "bad.sh")
            with open(bad, "wb") as fh:
                fh.write(b"\n".join(lines))
            rc_b, _, err_b = _run([bad, "--version"])
            self.assertEqual(rc_b, 1)
            self.assertIn("damaged or incomplete", err_b)

    def test_install_cli_migrates_legacy_layout_is_idempotent_and_uninstalls_cleanly(self):
        with tempfile.TemporaryDirectory() as root:
            legacy = os.path.join(root, "opt", APP)
            os.makedirs(os.path.join(legacy, "src", "apt_repo_guard"))
            with open(os.path.join(legacy, "VERSION"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("0.2.0\n")
            target = os.path.join(root, "usr", "local", "bin", APP)
            os.makedirs(os.path.dirname(target))
            with open(target, "w", encoding="utf-8", newline="\n") as fh:
                fh.write("#!/usr/bin/env python3\n# old v0.2 launcher\n")
            os.makedirs(os.path.join(root, "etc", "bash_completion.d"))

            rc_dry, out_dry, _ = _run([self.bundle, "--no-color", "install-cli", "--dry-run", "--root", root])
            self.assertEqual(rc_dry, 0)
            self.assertIn("migrated", out_dry)
            self.assertTrue(os.path.isdir(legacy), "dry-run must not touch anything")

            rc, out, err = _run([self.bundle, "--no-color", "install-cli", "--root", root])
            self.assertEqual(rc, 0, err)
            self.assertFalse(os.path.exists(legacy))
            with open(target, "rb") as fh, open(self.bundle, "rb") as src:
                self.assertEqual(fh.read(), src.read())
            comp = os.path.join(root, "etc", "bash_completion.d", APP)
            self.assertTrue(os.path.isfile(comp))
            menu_desk = os.path.join(root, "usr", "local", "share", "applications", APP + ".desktop")
            self.assertTrue(os.path.isfile(menu_desk))
            with open(menu_desk, "r", encoding="utf-8") as fh:
                md_txt = fh.read()
            self.assertIn("Name[ru]=", md_txt)
            self.assertIn("Name[hy]=", md_txt)

            rc2, out2, _ = _run([self.bundle, "--no-color", "install-cli", "--root", root])
            self.assertEqual(rc2, 0)
            self.assertIn("UP-TO-DATE", out2)

            # The installed copy runs on its own and can remove itself with zero leftovers
            rc_v, out_v, _ = _run([target, "--version"])
            self.assertEqual(out_v.strip(), "{} {}".format(APP, VERSION))
            rc_u, _, err_u = _run([target, "--no-color", "uninstall", "--yes", "--root", root])
            self.assertEqual(rc_u, 0, err_u)
            self.assertFalse(os.path.exists(target))
            self.assertFalse(os.path.exists(comp))
            self.assertFalse(os.path.exists(menu_desk))

    def test_downgrade_needs_explicit_yes(self):
        with tempfile.TemporaryDirectory() as root:
            target = os.path.join(root, "usr", "local", "bin", APP)
            os.makedirs(os.path.dirname(target))
            newer = "#!/usr/bin/env python3\n# SINGLE-FILE-BUNDLE app={} version=9.9.9 build=9.9.9+x\n".format(APP)
            with open(target, "w", encoding="ascii", newline="\n") as fh:
                fh.write(newer)
            rc, _, err = _run([self.bundle, "--no-color", "install-cli", "--root", root])
            self.assertEqual(rc, 1)
            self.assertIn("Refusing to downgrade", err)
            with open(target, "r", encoding="ascii") as fh:
                self.assertEqual(fh.read(), newer)
            rc_y, out_y, _ = _run([self.bundle, "--no-color", "install-cli", "--yes", "--root", root])
            self.assertEqual(rc_y, 0)
            self.assertIn("DOWNGRADED", out_y)

    def test_install_cli_from_source_tree_explains_how_to_install(self):
        err = io.StringIO()
        with tempfile.TemporaryDirectory() as root:
            rc = main(["--no-color", "install-cli", "--root", root], stdout=io.StringIO(), stderr=err)
        self.assertEqual(rc, EXIT_USAGE)
        self.assertIn("sudo ./install.sh", err.getvalue())

    def test_git_style_help_typos_short_flags_and_trilingual_i18n_parity(self):
        # git-style `help apply` prints subcommand help
        out_h = io.StringIO()
        rc_h = main(["help", "apply"], stdout=out_h, stderr=io.StringIO())
        self.assertEqual(rc_h, 0)
        self.assertIn("--dry-run", out_h.getvalue())
        self.assertIn("-n", out_h.getvalue())

        # Typo suggestion (`aply` -> `Did you mean: apply`, exit 2)
        err_t = io.StringIO()
        rc_t = main(["aply"], stdout=io.StringIO(), stderr=err_t)
        self.assertEqual(rc_t, EXIT_USAGE)
        self.assertIn("Did you mean", err_t.getvalue())
        self.assertIn("apply", err_t.getvalue())

        # Flags before subcommand survive argparse (`-y` before `uninstall -n`)
        with tempfile.TemporaryDirectory() as root:
            out_f = io.StringIO()
            rc_f = main(["-y", "--no-color", "uninstall", "-n", "--root", root], stdout=out_f, stderr=io.StringIO())
            self.assertEqual(rc_f, 0)

        # Trilingual i18n parity: English default, Russian & Armenian have 100% key coverage
        self.assertEqual(DEFAULT_LANG, "en")
        self.assertEqual(SUPPORTED_LANGS, ("en", "ru", "hy"))
        en_keys = set(STRINGS["en"].keys())
        for code in ("ru", "hy"):
            self.assertEqual(set(STRINGS[code].keys()), en_keys)
            for k, val in STRINGS[code].items():
                self.assertTrue(val.strip(), "Empty translation for {}:{}".format(code, k))
        with tempfile.TemporaryDirectory() as fake_home:
            self.assertEqual(load_saved_lang(home_dir=fake_home), "en")
            save_lang("hy", home_dir=fake_home)
            self.assertEqual(load_saved_lang(home_dir=fake_home), "hy")
            save_lang("ru", home_dir=fake_home)
            self.assertEqual(load_saved_lang(home_dir=fake_home), "ru")


if __name__ == "__main__":
    unittest.main()

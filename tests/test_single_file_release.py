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

_spec = importlib.util.spec_from_file_location("armath_repo_guard_build_script", os.path.join(REPO_ROOT, "scripts", "build.py"))
build_script = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_script)  # type: ignore

from armath_repo_guard.cli import main  # noqa: E402
from armath_repo_guard.tui import EXIT_USAGE  # noqa: E402

APP = "armath-repo-guard"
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
        self.assertEqual(os.listdir(out_dir), ["{}-v{}.sh".format(APP, VERSION)])
        self.assertEqual(os.path.basename(out_dir), "v" + VERSION)
        with open(self.bundle, "rb") as fh:
            raw = fh.read()
        raw.decode("ascii")
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.startswith(b"#!/usr/bin/env python3\n''''command -v python3"))
        self.assertIn("ARMATH-SINGLE-FILE-BUNDLE app={} version={} build={}+test".format(APP, VERSION, VERSION).encode("ascii"), raw[:4096])
        with tempfile.TemporaryDirectory() as tmp2:
            again = build_script.build(out_base=tmp2, build_id=VERSION + "+test", verify=False, quiet=True)
            with open(again, "rb") as fh:
                self.assertEqual(fh.read(), raw, "Same source + same build id must give byte-identical output")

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
            os.makedirs(os.path.join(legacy, "src", "armath_repo_guard"))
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

    def test_downgrade_needs_explicit_yes(self):
        with tempfile.TemporaryDirectory() as root:
            target = os.path.join(root, "usr", "local", "bin", APP)
            os.makedirs(os.path.dirname(target))
            newer = "#!/usr/bin/env python3\n# ARMATH-SINGLE-FILE-BUNDLE app={} version=9.9.9 build=9.9.9+x\n".format(APP)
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


if __name__ == "__main__":
    unittest.main()

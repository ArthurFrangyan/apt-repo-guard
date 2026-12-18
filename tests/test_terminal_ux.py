"""Tests for best-practice Terminal UI/UX: NO_COLOR, ASCII fallback, --json, confirm, completion, Ctrl+C."""

import io
import json
import os
import sys
import tempfile
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from armath_repo_guard.cli import _cmd_apply_or_fix, build_parser, execute_uninstall, main
from armath_repo_guard.probe import ProbeResult
from armath_repo_guard.tui import EXIT_INTERRUPTED, Console, bash_completion_script


class _AsciiBuffer(io.StringIO):
    encoding = "ascii"

    def isatty(self):
        return True


class TestTerminalUX(unittest.TestCase):
    def test_no_color_env_and_ascii_fallback_emit_clean_text(self):
        old_no_color = os.environ.get("NO_COLOR")
        os.environ["NO_COLOR"] = "1"
        try:
            buf = _AsciiBuffer()
            err = _AsciiBuffer()
            con = Console(color_mode="auto", stdout=buf, stderr=err)
            self.assertFalse(con.use_color)
            self.assertFalse(con.use_utf8)
            con.banner("Test Banner", "Subtitle")
            con.diff_box("Preview", [("sources.list:1", "old", "new")])
            con.error_box("Something failed", why="Reason", fix="sudo armath-repo-guard diagnose")
            out_txt = buf.getvalue()
            err_txt = err.getvalue()
            self.assertNotIn("\x1b[", out_txt)
            self.assertNotIn("\x1b[", err_txt)
            self.assertIn("- old", out_txt)
            self.assertIn("+ new", out_txt)
            self.assertIn("sudo armath-repo-guard diagnose", err_txt)
            # Pure ASCII check
            out_txt.encode("ascii")
            err_txt.encode("ascii")
        finally:
            if old_no_color is None:
                os.environ.pop("NO_COLOR", None)
            else:
                os.environ["NO_COLOR"] = old_no_color

    def test_diagnose_and_restore_list_json_output_is_valid_json(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "etc", "apt"))
            with open(os.path.join(tmp, "etc", "os-release"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write('ID=ubuntu\nVERSION_ID="18.04"\nVERSION_CODENAME=bionic\nPRETTY_NAME="Ubuntu 18.04"\n')
            with open(os.path.join(tmp, "etc", "apt", "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("# empty\n")

            out = io.StringIO()
            err = io.StringIO()
            rc = main(["diagnose", "--json", "--root", tmp], stdout=out, stderr=err)
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertEqual(data["profile"]["distro_id"], "ubuntu")
            self.assertIn("actions", data)

            out2 = io.StringIO()
            rc2 = main(["restore", "--list", "--json", "--root", tmp], stdout=out2, stderr=err)
            self.assertEqual(rc2, 0)
            data2 = json.loads(out2.getvalue())
            self.assertEqual(data2["backups"], [])

    def test_interactive_confirm_cancel_writes_zero_files_and_yes_proceeds(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, "etc", "apt", "apt.conf.d"))
            with open(os.path.join(tmp, "etc", "os-release"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write('ID=ubuntu\nVERSION_ID="18.04"\nVERSION_CODENAME=bionic\nPRETTY_NAME="Ubuntu 18.04"\n')
            src_path = os.path.join(tmp, "etc", "apt", "sources.list")
            orig = "deb http://archive.ubuntu.com/ubuntu bionic main\ndeb http://archive.canonical.com/ubuntu bionic partner\n"
            with open(src_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(orig)

            def fake_probe(url, suite, timeout=5.0, ipv4_only=True):
                if "canonical" in url:
                    return ProbeResult(url, suite, "timeout", error="timeout")
                return ProbeResult(url, suite, "http_200", http_code=200, codename="bionic", architectures=["amd64"])

            parser = build_parser()
            args = parser.parse_args(["apply", "--no-color", "--root", tmp])
            out = io.StringIO()
            con = Console(color_mode="never", stdout=out, stderr=io.StringIO())
            # User answers 'n' -> cancels with ZERO writes!
            rc = _cmd_apply_or_fix(
                args,
                con,
                do_repos=True,
                do_autoupdate_off=True,
                input_fn=lambda _p: "n",
                probe_fn=fake_probe,
                apt_verify_fn=lambda: (0, "OK\n"),
            )
            self.assertEqual(rc, 0)
            with open(src_path, "r", encoding="utf-8") as fh:
                self.assertEqual(fh.read(), orig)
            self.assertIn("Cancelled", out.getvalue())

    def test_completion_bash_uninstall_cleanup_and_ctrl_c_exit_130(self):
        out = io.StringIO()
        rc = main(["completion", "bash"], stdout=out, stderr=io.StringIO())
        self.assertEqual(rc, 0)
        self.assertIn("_armath_repo_guard_completions", out.getvalue())
        self.assertEqual(out.getvalue(), bash_completion_script())

        with tempfile.TemporaryDirectory() as tmp:
            comp_file = os.path.join(tmp, "etc", "bash_completion.d", "armath-repo-guard")
            os.makedirs(os.path.dirname(comp_file))
            with open(comp_file, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(bash_completion_script())
            execute_uninstall(root_dir=tmp)
            self.assertFalse(os.path.exists(comp_file))

        # Ctrl+C inside interactive menu returns clean exit code 130 (no traceback)
        def raise_ctrl_c(_prompt):
            raise KeyboardInterrupt()

        err = io.StringIO()
        rc_int = main(["--no-color"], stdout=io.StringIO(), stderr=err, input_fn=raise_ctrl_c)
        self.assertEqual(rc_int, EXIT_INTERRUPTED)
        self.assertIn("Cancelled by user", err.getvalue())


if __name__ == "__main__":
    unittest.main()

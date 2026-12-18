"""Live local HTTP mock mirror tests for Ubuntu 18.04, full-EOL Ubuntu, Raspbian 10, offline labs, and armv7l."""

import http.server
import os
import socketserver
import sys
import tempfile
import threading
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
SRC_DIR = os.path.join(REPO_ROOT, "src")
if SRC_DIR not in sys.path:
    sys.path.insert(0, SRC_DIR)

from armath_repo_guard.distro import SystemProfile
from armath_repo_guard.probe import ProbeResult, probe_apt_repo
from armath_repo_guard.sources import (
    apply_source_plan,
    classify_apt_update_output,
    parse_sources_files,
    plan_repo_repairs,
)


class _MockMirrorServer(object):
    """Tiny local HTTP server simulating live 200 InRelease, 404 EOL mirrors, and 504 dead partner mirrors."""

    def __init__(self, routes):
        self.routes = routes
        routes_ref = routes

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                item = routes_ref.get(self.path)
                if item is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                code, body = item
                self.send_response(code)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(body.encode("utf-8"))

            def log_message(self, format, *args):
                return

        class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
            daemon_threads = True

        self._httpd = _ThreadedHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self._httpd.server_address[1]
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)

    def __enter__(self):
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb):
        self._httpd.shutdown()
        self._httpd.server_close()


def _release_body(codename, suite, arches):
    return "Origin: Test\nSuite: {}\nCodename: {}\nArchitectures: {}\n".format(suite, codename, arches)


class TestMirrorProbingAndSources(unittest.TestCase):
    def test_ubuntu_1804_today_keeps_live_mirrors_and_disables_only_dead_partner(self):
        routes = {
            "/ubuntu-active/dists/bionic/InRelease": (200, _release_body("bionic", "bionic", "amd64 i386")),
            "/ubuntu-sec/dists/bionic-security/InRelease": (200, _release_body("bionic", "bionic-security", "amd64 i386")),
            "/pop-ppa/dists/bionic/InRelease": (200, _release_body("bionic", "bionic", "amd64")),
            "/canonical-partner/dists/bionic/InRelease": (504, "Gateway Timeout"),
        }
        with _MockMirrorServer(routes) as srv, tempfile.TemporaryDirectory() as tmp:
            apt_dir = os.path.join(tmp, "etc", "apt")
            list_d = os.path.join(apt_dir, "sources.list.d")
            os.makedirs(list_d)
            base = "http://127.0.0.1:{}".format(srv.port)
            with open(os.path.join(apt_dir, "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb {}/ubuntu-active bionic main universe\n".format(base))
                fh.write("deb {}/ubuntu-sec bionic-security main\n".format(base))
                fh.write("deb {}/canonical-partner bionic partner\n".format(base))
            with open(os.path.join(list_d, "system76-pop.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb {}/pop-ppa bionic main\n".format(base))

            entries = parse_sources_files(root_dir=tmp)
            # Mark categories matching real Ubuntu hostnames while probing our local HTTP mock server!
            entries[0].category = "official_ubuntu"
            entries[1].category = "official_ubuntu"
            entries[2].category = "canonical_partner"
            entries[3].category = "third_party"

            profile = SystemProfile(distro_id="ubuntu", version_id="18.04", codename="bionic", primary_arch="amd64")
            plan = plan_repo_repairs(entries, profile, probe_fn=probe_apt_repo)

            self.assertFalse(plan.offline_detected)
            self.assertEqual([a.action for a in plan.actions], ["keep", "keep", "disable_line", "keep"])

            modified = apply_source_plan(plan)
            self.assertEqual(len(modified), 1)
            with open(os.path.join(apt_dir, "sources.list"), "r", encoding="utf-8") as fh:
                updated = fh.read()
            self.assertIn("deb {}/ubuntu-active bionic main universe".format(base), updated)
            self.assertIn("# [armath-repo-guard: disabled retired unreachable Canonical Partner repo]", updated)

    def test_offline_lab_refuses_to_modify_or_disable_any_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            apt_dir = os.path.join(tmp, "etc", "apt")
            os.makedirs(apt_dir)
            with open(os.path.join(apt_dir, "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb http://archive.ubuntu.com/ubuntu bionic main\n")
                fh.write("deb http://archive.canonical.com/ubuntu bionic partner\n")

            entries = parse_sources_files(root_dir=tmp)
            profile = SystemProfile(distro_id="ubuntu", version_id="18.04", codename="bionic", primary_arch="amd64")

            def fake_offline(url, suite, timeout=5.0, ipv4_only=True):
                return ProbeResult(url, suite, "network_error", error="Network is unreachable")

            plan = plan_repo_repairs(entries, profile, probe_fn=fake_offline)
            self.assertTrue(plan.offline_detected)
            self.assertFalse(plan.has_source_edits)
            self.assertTrue(all(a.action == "keep" for a in plan.actions))

    def test_ubuntu_full_eol_migrates_only_when_old_releases_verified_200(self):
        routes = {
            "/old-releases/dists/xenial/InRelease": (200, _release_body("xenial", "xenial", "amd64 i386")),
            "/bad-archive/dists/xenial/InRelease": (200, _release_body("focal", "focal", "amd64")),
        }
        with _MockMirrorServer(routes) as srv, tempfile.TemporaryDirectory() as tmp:
            apt_dir = os.path.join(tmp, "etc", "apt")
            os.makedirs(apt_dir)
            base = "http://127.0.0.1:{}".format(srv.port)
            with open(os.path.join(apt_dir, "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb {}/dead-ubuntu xenial main\n".format(base))

            entries = parse_sources_files(root_dir=tmp)
            entries[0].category = "official_ubuntu"
            profile = SystemProfile(distro_id="ubuntu", version_id="16.04", codename="xenial", primary_arch="amd64")

            # 1. Wrong codename on candidate archive -> REFUSES to rewrite!
            bad_plan = plan_repo_repairs(
                entries,
                profile,
                probe_fn=probe_apt_repo,
                candidate_map={base + "/dead-ubuntu": base + "/bad-archive"},
            )
            self.assertEqual(bad_plan.actions[0].action, "warn_only")

            # 2. Verified HTTP 200 + matching Codename & arch -> rewrites cleanly!
            good_plan = plan_repo_repairs(
                entries,
                profile,
                probe_fn=probe_apt_repo,
                candidate_map={base + "/dead-ubuntu": base + "/old-releases"},
            )
            self.assertEqual(good_plan.actions[0].action, "rewrite_url")
            self.assertIn("/old-releases xenial main", good_plan.actions[0].new_line)

    def test_raspbian_buster_migrates_only_404_raspbian_and_handles_armv7l_safely(self):
        routes = {
            "/legacy-raspbian/dists/buster/InRelease": (200, _release_body("buster", "oldoldstable", "armhf")),
            "/rpi-foundation/dists/buster/InRelease": (200, _release_body("buster", "oldoldstable", "armhf")),
        }
        with _MockMirrorServer(routes) as srv, tempfile.TemporaryDirectory() as tmp:
            apt_dir = os.path.join(tmp, "etc", "apt")
            list_d = os.path.join(apt_dir, "sources.list.d")
            os.makedirs(list_d)
            base = "http://127.0.0.1:{}".format(srv.port)
            with open(os.path.join(apt_dir, "sources.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb {}/dead-raspbian buster main contrib non-free rpi\n".format(base))
            with open(os.path.join(list_d, "raspi.list"), "w", encoding="utf-8", newline="\n") as fh:
                fh.write("deb {}/rpi-foundation buster main\n".format(base))

            entries = parse_sources_files(root_dir=tmp)
            entries[0].category = "official_raspbian"
            entries[1].category = "rpi_foundation"

            # Case A: 0 installed armv7l packages -> safe to remove bogus foreign arch!
            prof_unused = SystemProfile(
                distro_id="raspbian",
                version_id="10",
                codename="buster",
                primary_arch="armhf",
                foreign_archs=["armv7l"],
                foreign_arch_package_counts={"armv7l": 0},
            )
            plan_a = plan_repo_repairs(
                entries,
                prof_unused,
                probe_fn=probe_apt_repo,
                candidate_map={base + "/dead-raspbian": base + "/legacy-raspbian"},
            )
            self.assertEqual(plan_a.remove_foreign_archs, ["armv7l"])
            self.assertEqual([a.action for a in plan_a.actions], ["rewrite_url", "keep"])

            # Case B: 1 installed armv7l package -> keep dpkg arch untouched & pin [arch=armhf]!
            prof_used = SystemProfile(
                distro_id="raspbian",
                version_id="10",
                codename="buster",
                primary_arch="armhf",
                foreign_archs=["armv7l"],
                foreign_arch_package_counts={"armv7l": 1},
            )
            plan_b = plan_repo_repairs(
                entries,
                prof_used,
                probe_fn=probe_apt_repo,
                candidate_map={base + "/dead-raspbian": base + "/legacy-raspbian"},
            )
            self.assertEqual(plan_b.remove_foreign_archs, [])
            self.assertEqual(plan_b.pin_arch_fallback, "armhf")
            self.assertIn("[arch=armhf]", plan_b.actions[0].new_line)
            self.assertIn("[arch=armhf]", plan_b.actions[1].new_line)

    def test_apt_update_error_classifier_explains_real_lab_errors(self):
        sample_log = (
            "W: Failed to fetch http://archive.canonical.com/ubuntu/dists/bionic/InRelease  Connection timed out\n"
            "N: Skipping acquire of configured file 'main/binary-armv7l/Packages' as repository 'x' doesn't support architecture 'armv7l'\n"
            "W: GPG error: https://deb.nodesource.com/node_13.x buster InRelease: The following signatures were invalid: EXPKEYSIG 1655A0AB68576280\n"
            "E: Release file for http://legacy.raspbian.org/raspbian/dists/buster/InRelease is not valid yet\n"
        )
        findings = classify_apt_update_output(sample_log)
        codes = set(f["code"] for f in findings)
        self.assertIn("canonical_partner_dead", codes)
        self.assertIn("bogus_armv7l_arch", codes)
        self.assertIn("gpg_key_issue", codes)
        self.assertIn("clock_skew", codes)


if __name__ == "__main__":
    unittest.main()

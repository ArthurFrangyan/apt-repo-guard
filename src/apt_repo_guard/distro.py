"""OS, dpkg architecture, IPv6 route, clock sanity, and browser version inspector (Python 3.6+)."""

import datetime
import os
import platform
import subprocess
from typing import Dict, List, Optional, Tuple


class SystemProfile(object):
    """Snapshot of the target Linux system used for safe APT & auto-update decisions."""

    def __init__(
        self,
        distro_id="unknown",
        id_like="",
        version_id="",
        codename="",
        pretty_name="",
        primary_arch="",
        foreign_archs=None,
        foreign_arch_package_counts=None,
        has_ipv6_default_route=False,
        clock_year=2026,
        browsers=None,
    ):
        # type: (str, str, str, str, str, str, Optional[List[str]], Optional[Dict[str, int]], bool, int, Optional[Dict[str, str]]) -> None
        self.distro_id = distro_id
        self.id_like = id_like
        self.version_id = version_id
        self.codename = codename
        self.pretty_name = pretty_name
        self.primary_arch = primary_arch
        self.foreign_archs = list(foreign_archs or [])
        self.foreign_arch_package_counts = dict(foreign_arch_package_counts or {})
        self.has_ipv6_default_route = bool(has_ipv6_default_route)
        self.clock_year = int(clock_year)
        self.browsers = dict(browsers or {})

    @property
    def clock_looks_wrong(self):
        # type: () -> bool
        return self.clock_year < 2024

    def to_dict(self):
        # type: () -> Dict[str, object]
        return {
            "distro_id": self.distro_id,
            "id_like": self.id_like,
            "version_id": self.version_id,
            "codename": self.codename,
            "pretty_name": self.pretty_name,
            "primary_arch": self.primary_arch,
            "foreign_archs": list(self.foreign_archs),
            "foreign_arch_package_counts": dict(self.foreign_arch_package_counts),
            "has_ipv6_default_route": self.has_ipv6_default_route,
            "clock_year": self.clock_year,
            "clock_looks_wrong": self.clock_looks_wrong,
            "browsers": dict(self.browsers),
        }


def _run_cmd(cmd):
    # type: (List[str]) -> Tuple[int, str, str]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=15,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


def parse_os_release(path):
    # type: (str) -> Dict[str, str]
    data = {}  # type: Dict[str, str]
    if not os.path.isfile(path):
        return data
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            data[key.strip()] = val
    return data


def _detect_dpkg_arches():
    # type: () -> Tuple[str, List[str], Dict[str, int]]
    rc, primary, _ = _run_cmd(["dpkg", "--print-architecture"])
    if rc != 0:
        primary = ""
    rc2, foreign_out, _ = _run_cmd(["dpkg", "--print-foreign-architectures"])
    foreign = [ln.strip() for ln in foreign_out.splitlines() if ln.strip()] if rc2 == 0 else []

    counts = {}  # type: Dict[str, int]
    if foreign:
        for arch in foreign:
            counts[arch] = 0
        rc3, query_out, _ = _run_cmd(
            ["dpkg-query", "-W", "-f=${Status}\t${Architecture}\n"]
        )
        if rc3 == 0:
            for line in query_out.splitlines():
                parts = line.split("\t")
                if len(parts) == 2 and "installed" in parts[0]:
                    pkg_arch = parts[1].strip()
                    if pkg_arch in counts:
                        counts[pkg_arch] += 1
    return primary, foreign, counts


def _detect_ipv6_default_route():
    # type: () -> bool
    if os.name != "posix":
        return False
    rc, out, _ = _run_cmd(["ip", "-6", "route", "show", "default"])
    return rc == 0 and bool(out.strip())


def _detect_installed_browsers():
    # type: () -> Dict[str, str]
    found = {}  # type: Dict[str, str]
    for pkg in ("chromium-browser", "chromium", "google-chrome-stable", "firefox", "firefox-esr"):
        rc, out, _ = _run_cmd(["dpkg-query", "-W", "-f=${Status}\t${Version}", pkg])
        if rc == 0 and "\t" in out:
            status_str, ver = out.split("\t", 1)
            if "install ok installed" in status_str:
                found[pkg] = ver.strip()
    return found


def detect_system_profile(root_dir="/"):
    # type: (str) -> SystemProfile
    os_release_path = os.path.join(root_dir, "etc", "os-release")
    meta = parse_os_release(os_release_path)
    distro_id = meta.get("ID", "unknown").lower()
    id_like = meta.get("ID_LIKE", "").lower()
    version_id = meta.get("VERSION_ID", "")
    codename = meta.get("VERSION_CODENAME", "").lower()
    if not codename and "(" in meta.get("VERSION", ""):
        # Fallback for older Debian/Ubuntu /etc/os-release lacking VERSION_CODENAME
        inside = meta.get("VERSION", "").split("(", 1)[1].split(")", 1)[0].strip()
        codename = inside.split()[0].lower() if inside else ""
    pretty_name = meta.get("PRETTY_NAME", platform.platform())

    use_host_cmds = os.path.realpath(root_dir) == os.path.realpath("/") and os.name == "posix"
    if use_host_cmds:
        primary_arch, foreign_archs, foreign_counts = _detect_dpkg_arches()
        has_ipv6 = _detect_ipv6_default_route()
        browsers = _detect_installed_browsers()
    else:
        primary_arch = "amd64" if distro_id == "ubuntu" else "armhf"
        foreign_archs = []
        foreign_counts = {}
        arch_file = os.path.join(root_dir, "var", "lib", "dpkg", "arch")
        if os.path.isfile(arch_file):
            with open(arch_file, "r", encoding="utf-8", errors="replace") as fh:
                arches = [ln.strip() for ln in fh if ln.strip()]
            if arches:
                primary_arch = arches[0]
                foreign_archs = arches[1:]
                for a in foreign_archs:
                    foreign_counts[a] = 0
        has_ipv6 = False
        browsers = {}

    now_year = datetime.datetime.now(datetime.timezone.utc).year
    return SystemProfile(
        distro_id=distro_id,
        id_like=id_like,
        version_id=version_id,
        codename=codename,
        pretty_name=pretty_name,
        primary_arch=primary_arch,
        foreign_archs=foreign_archs,
        foreign_arch_package_counts=foreign_counts,
        has_ipv6_default_route=has_ipv6,
        clock_year=now_year,
        browsers=browsers,
    )

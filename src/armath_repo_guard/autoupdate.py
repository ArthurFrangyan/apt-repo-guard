"""Reversible background auto-update controller for Ubuntu, Raspbian, and Debian (Python 3.6+)."""

import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple

NO_AUTOUPDATE_CONF = "99-armath-no-autoupdate"
MANAGED_UNITS = (
    "apt-daily.timer",
    "apt-daily-upgrade.timer",
    "unattended-upgrades.service",
)


def _run_systemctl(args):
    # type: (List[str]) -> Tuple[int, str, str]
    try:
        proc = subprocess.run(
            ["systemctl"] + args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=15,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 127, "", str(exc)


def _is_live_linux_root(root_dir):
    # type: (str) -> bool
    return os.name == "posix" and os.path.realpath(root_dir) == os.path.realpath("/")


def inspect_autoupdate_state(root_dir="/"):
    # type: (str) -> Dict[str, object]
    conf_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", NO_AUTOUPDATE_CONF)
    rel_path = os.path.join(root_dir, "etc", "update-manager", "release-upgrades")

    release_prompt = ""
    if os.path.isfile(rel_path):
        with open(rel_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.match(r"^\s*Prompt\s*=\s*(\S+)", line)
                if m:
                    release_prompt = m.group(1).strip()

    units = {}  # type: Dict[str, str]
    if _is_live_linux_root(root_dir):
        for unit in MANAGED_UNITS:
            rc, out, _ = _run_systemctl(["is-enabled", unit])
            if rc == 0:
                units[unit] = out or "enabled"
            else:
                units[unit] = out or "not-found"

    return {
        "no_autoupdate_conf_exists": os.path.isfile(conf_path),
        "no_autoupdate_conf_path": conf_path,
        "release_upgrades_exists": os.path.isfile(rel_path),
        "release_upgrades_prompt": release_prompt,
        "systemd_units": units,
    }


def set_autoupdate_off(root_dir="/", dry_run=False):
    # type: (str, bool) -> Tuple[List[str], List[str]]
    """Disable APT periodic updates, systemd apt timers, and Ubuntu release-upgrade prompts."""
    notes = []  # type: List[str]
    created_files = []  # type: List[str]

    conf_dir = os.path.join(root_dir, "etc", "apt", "apt.conf.d")
    conf_path = os.path.join(conf_dir, NO_AUTOUPDATE_CONF)
    existed_before = os.path.isfile(conf_path)
    conf_content = (
        "// Managed by armath-repo-guard — disables background APT auto-updates & dpkg lock storms\n"
        'APT::Periodic::Enable "0";\n'
        'APT::Periodic::Update-Package-Lists "0";\n'
        'APT::Periodic::Download-Upgradeable-Packages "0";\n'
        'APT::Periodic::AutocleanInterval "0";\n'
        'APT::Periodic::Unattended-Upgrade "0";\n'
    )

    if dry_run:
        notes.append("[DRY-RUN] Would write {}".format(conf_path))
    else:
        os.makedirs(conf_dir, exist_ok=True)
        tmp_path = conf_path + ".armath-tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(conf_content)
        os.replace(tmp_path, conf_path)
        if not existed_before:
            created_files.append(conf_path)
        notes.append("Disabled APT::Periodic auto-updates via {}".format(conf_path))

    rel_path = os.path.join(root_dir, "etc", "update-manager", "release-upgrades")
    if os.path.isfile(rel_path):
        with open(rel_path, "r", encoding="utf-8", errors="replace") as fh:
            raw = fh.read()
        if re.search(r"(?m)^\s*Prompt\s*=\s*\S+", raw):
            updated = re.sub(r"(?m)^\s*Prompt\s*=\s*\S+", "Prompt=never", raw)
        else:
            updated = raw.rstrip("\r\n") + "\nPrompt=never\n"
        if updated != raw:
            if dry_run:
                notes.append("[DRY-RUN] Would set Prompt=never in {}".format(rel_path))
            else:
                tmp_rel = rel_path + ".armath-tmp"
                with open(tmp_rel, "w", encoding="utf-8", newline="\n") as fh:
                    fh.write(updated.replace("\r\n", "\n"))
                os.replace(tmp_rel, rel_path)
                notes.append("Set Prompt=never in {}".format(rel_path))
        else:
            notes.append("Ubuntu release-upgrades already set to Prompt=never")

    if _is_live_linux_root(root_dir):
        for unit in MANAGED_UNITS:
            rc, state, _ = _run_systemctl(["is-enabled", unit])
            if state in ("enabled", "enabled-runtime") or rc == 0:
                if dry_run:
                    notes.append("[DRY-RUN] Would stop & disable {}".format(unit))
                else:
                    _run_systemctl(["stop", unit])
                    _run_systemctl(["disable", unit])
                    notes.append("Stopped & disabled {}".format(unit))
            else:
                notes.append("Unit {} already {}".format(unit, state or "inactive"))

    return notes, created_files


def set_autoupdate_on(root_dir="/", prior_unit_states=None, dry_run=False):
    # type: (str, Optional[Dict[str, str]], bool) -> List[str]
    """Re-enable background auto-updates cleanly (reverses `autoupdate off`)."""
    notes = []  # type: List[str]
    conf_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", NO_AUTOUPDATE_CONF)
    if os.path.isfile(conf_path):
        if dry_run:
            notes.append("[DRY-RUN] Would remove {}".format(conf_path))
        else:
            os.remove(conf_path)
            notes.append("Removed {}".format(conf_path))

    if _is_live_linux_root(root_dir):
        states = prior_unit_states or {u: "enabled" for u in MANAGED_UNITS}
        for unit, prev_state in states.items():
            if prev_state in ("enabled", "enabled-runtime"):
                if dry_run:
                    notes.append("[DRY-RUN] Would re-enable {}".format(unit))
                else:
                    _run_systemctl(["enable", unit])
                    _run_systemctl(["start", unit])
                    notes.append("Re-enabled & started {}".format(unit))
    return notes

"""Reversible Ubuntu auto-update & shutdown-update loop blocker (Python 3.6+ stdlib)."""

import os
import re
import subprocess
from typing import Dict, List, Optional, Tuple

NO_AUTOUPDATE_CONF = "99-apt-repo-guard-no-autoupdate"
POLKIT_PKLA_REL = os.path.join(
    "etc", "polkit-1", "localauthority", "50-local.d", "99-apt-repo-guard-disable-offline-update.pkla"
)
POLKIT_RULES_REL = os.path.join(
    "etc", "polkit-1", "rules.d", "99-apt-repo-guard-disable-offline-update.rules"
)
DCONF_PROFILE_REL = os.path.join("etc", "dconf", "profile", "user")
DCONF_DB_REL = os.path.join("etc", "dconf", "db", "local.d", "99-apt-repo-guard-no-autoupdate")
STAGED_UPDATE_RELS = (
    "system-update",
    os.path.join("var", "lib", "PackageKit", "prepared-update"),
    os.path.join("var", "lib", "PackageKit", "offline-update-action"),
)
MANAGED_UNITS = (
    "apt-daily.timer",
    "apt-daily-upgrade.timer",
    "apt-daily.service",
    "apt-daily-upgrade.service",
    "unattended-upgrades.service",
    "packagekit-offline-update.service",
)
MASKED_UNITS = ("packagekit-offline-update.service",)


def _run_cmd(args):
    # type: (List[str]) -> Tuple[int, str, str]
    try:
        proc = subprocess.run(
            args,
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


def _atomic_write(path, content):
    # type: (str, str) -> bool
    existed = os.path.isfile(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = path + ".apt-repo-guard-tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(content)
    os.replace(tmp_path, path)
    return not existed


def inspect_autoupdate_state(root_dir="/"):
    # type: (str) -> Dict[str, object]
    conf_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", NO_AUTOUPDATE_CONF)
    rel_path = os.path.join(root_dir, "etc", "update-manager", "release-upgrades")
    pkla_path = os.path.join(root_dir, POLKIT_PKLA_REL)
    rules_path = os.path.join(root_dir, POLKIT_RULES_REL)
    dconf_path = os.path.join(root_dir, DCONF_DB_REL)

    release_prompt = ""
    if os.path.isfile(rel_path):
        with open(rel_path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                m = re.match(r"^\s*Prompt\s*=\s*(\S+)", line)
                if m:
                    release_prompt = m.group(1).strip()

    staged_files = []  # type: List[str]
    for rel in STAGED_UPDATE_RELS:
        p = os.path.join(root_dir, rel)
        if os.path.islink(p) or os.path.isfile(p):
            staged_files.append(p)

    units = {}  # type: Dict[str, str]
    if _is_live_linux_root(root_dir):
        for unit in MANAGED_UNITS:
            rc, out, _ = _run_cmd(["systemctl", "is-enabled", unit])
            if rc == 0:
                units[unit] = out or "enabled"
            else:
                units[unit] = out or "not-found"

    return {
        "no_autoupdate_conf_exists": os.path.isfile(conf_path),
        "no_autoupdate_conf_path": conf_path,
        "polkit_shutdown_block_active": os.path.isfile(pkla_path) or os.path.isfile(rules_path),
        "dconf_no_autoupdate_exists": os.path.isfile(dconf_path),
        "staged_offline_update": bool(staged_files),
        "staged_offline_update_files": staged_files,
        "release_upgrades_exists": os.path.isfile(rel_path),
        "release_upgrades_prompt": release_prompt,
        "systemd_units": units,
    }


def autoupdate_needs_changes(root_dir="/"):
    # type: (str) -> bool
    """Return True if any Ubuntu auto-update / shutdown-update blocker still needs to be applied."""
    state = inspect_autoupdate_state(root_dir=root_dir)
    if not state["no_autoupdate_conf_exists"]:
        return True
    if not state["polkit_shutdown_block_active"]:
        return True
    if not state["dconf_no_autoupdate_exists"]:
        return True
    if state["staged_offline_update"]:
        return True
    if state["release_upgrades_exists"] and state["release_upgrades_prompt"] != "never":
        return True
    units = state.get("systemd_units", {})
    if isinstance(units, dict):
        for unit, st in units.items():
            if unit in MASKED_UNITS and st != "masked" and st != "not-found":
                return True
            if unit not in MASKED_UNITS and st in ("enabled", "enabled-runtime"):
                return True
    return False


def set_autoupdate_off(root_dir="/", dry_run=False):
    # type: (str, bool) -> Tuple[List[str], List[str]]
    """Disable Ubuntu background auto-updates AND stuck shutdown/offline updates cleanly."""
    notes = []  # type: List[str]
    created_files = []  # type: List[str]

    # 1. Disable APT::Periodic + Unattended-Upgrade::InstallOnShutdown
    conf_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", NO_AUTOUPDATE_CONF)
    conf_content = (
        "// Managed by apt-repo-guard — disables Ubuntu background & shutdown auto-updates\n"
        'APT::Periodic::Enable "0";\n'
        'APT::Periodic::Update-Package-Lists "0";\n'
        'APT::Periodic::Download-Upgradeable-Packages "0";\n'
        'APT::Periodic::AutocleanInterval "0";\n'
        'APT::Periodic::Unattended-Upgrade "0";\n'
        'Unattended-Upgrade::InstallOnShutdown "false";\n'
    )
    if dry_run:
        notes.append("[DRY-RUN] Would write {} (APT::Periodic=0 + InstallOnShutdown=false)".format(conf_path))
    else:
        if _atomic_write(conf_path, conf_content):
            created_files.append(conf_path)
        notes.append("Disabled APT::Periodic & InstallOnShutdown via {}".format(conf_path))

    # 2. Clear stuck staged PackageKit offline shutdown update markers (/system-update, prepared-update)
    for rel in STAGED_UPDATE_RELS:
        marker = os.path.join(root_dir, rel)
        if os.path.islink(marker) or os.path.isfile(marker):
            if dry_run:
                notes.append("[DRY-RUN] Would remove stuck shutdown update marker {}".format(marker))
            else:
                os.unlink(marker)
                notes.append("Removed stuck shutdown/offline update marker {}".format(marker))

    # 3. Block GNOME's shutdown "Install pending software updates" checkbox via Polkit (.pkla for 18.04-22.04 + .rules for 24.04+)
    pkla_path = os.path.join(root_dir, POLKIT_PKLA_REL)
    pkla_content = (
        "[Disable PackageKit Offline Update on Shutdown]\n"
        "Identity=unix-user:*\n"
        "Action=org.freedesktop.packagekit.trigger-offline-update\n"
        "ResultAny=no\n"
        "ResultInactive=no\n"
        "ResultActive=no\n"
    )
    rules_path = os.path.join(root_dir, POLKIT_RULES_REL)
    rules_content = (
        "// Managed by apt-repo-guard — hides/blocks GNOME shutdown offline update trigger\n"
        "polkit.addRule(function(action, subject) {\n"
        '    if (action.id == "org.freedesktop.packagekit.trigger-offline-update") {\n'
        "        return polkit.Result.NO;\n"
        "    }\n"
        "});\n"
    )
    if dry_run:
        notes.append("[DRY-RUN] Would write Polkit shutdown-update blockers ({} & {})".format(pkla_path, rules_path))
    else:
        if _atomic_write(pkla_path, pkla_content):
            created_files.append(pkla_path)
        if _atomic_write(rules_path, rules_content):
            created_files.append(rules_path)
        notes.append("Blocked GNOME/PackageKit shutdown update trigger via Polkit (.pkla & .rules)")

    # 4. Disable GNOME Software background update downloading via system-wide dconf override
    dconf_profile = os.path.join(root_dir, DCONF_PROFILE_REL)
    dconf_db = os.path.join(root_dir, DCONF_DB_REL)
    dconf_content = (
        "# Managed by apt-repo-guard — stops GNOME Software staging shutdown updates\n"
        "[org/gnome/software]\n"
        "download-updates=false\n"
        "download-updates-notify=false\n"
        "allow-updates=false\n"
    )
    if dry_run:
        notes.append("[DRY-RUN] Would write GNOME Software dconf override {}".format(dconf_db))
    else:
        if not os.path.isfile(dconf_profile):
            if _atomic_write(dconf_profile, "user-db:user\nsystem-db:local\n"):
                created_files.append(dconf_profile)
        if _atomic_write(dconf_db, dconf_content):
            created_files.append(dconf_db)
        notes.append("Disabled GNOME Software background update downloads via {}".format(dconf_db))
        if _is_live_linux_root(root_dir):
            _run_cmd(["dconf", "update"])

    # 5. Disable Ubuntu release-upgrade prompts (Prompt=never)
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
                _atomic_write(rel_path, updated.replace("\r\n", "\n"))
                notes.append("Set Prompt=never in {}".format(rel_path))
        else:
            notes.append("Ubuntu release-upgrades already set to Prompt=never")

    # 6. Stop/disable systemd APT & shutdown-update units on live Linux
    if _is_live_linux_root(root_dir):
        for unit in MANAGED_UNITS:
            rc, state, _ = _run_cmd(["systemctl", "is-enabled", unit])
            if state == "not-found" or (rc != 0 and not state):
                continue
            if unit in MASKED_UNITS:
                if dry_run:
                    notes.append("[DRY-RUN] Would stop & mask {}".format(unit))
                else:
                    _run_cmd(["systemctl", "stop", unit])
                    _run_cmd(["systemctl", "mask", unit])
                    notes.append("Stopped & masked {} (blocks offline shutdown update hijack)".format(unit))
            elif state in ("enabled", "enabled-runtime", "static") or rc == 0:
                if dry_run:
                    notes.append("[DRY-RUN] Would stop & disable {}".format(unit))
                else:
                    _run_cmd(["systemctl", "stop", unit])
                    _run_cmd(["systemctl", "disable", unit])
                    notes.append("Stopped & disabled {}".format(unit))

    return notes, created_files


def set_autoupdate_on(root_dir="/", prior_unit_states=None, dry_run=False):
    # type: (str, Optional[Dict[str, str]], bool) -> List[str]
    """Re-enable Ubuntu background & shutdown updates cleanly (reverses `autoupdate off`)."""
    notes = []  # type: List[str]
    removable = (
        os.path.join(root_dir, "etc", "apt", "apt.conf.d", NO_AUTOUPDATE_CONF),
        os.path.join(root_dir, POLKIT_PKLA_REL),
        os.path.join(root_dir, POLKIT_RULES_REL),
        os.path.join(root_dir, DCONF_DB_REL),
    )
    removed_dconf = False
    for path in removable:
        if os.path.isfile(path):
            if dry_run:
                notes.append("[DRY-RUN] Would remove {}".format(path))
            else:
                os.remove(path)
                notes.append("Removed {}".format(path))
                if path.endswith(os.path.basename(DCONF_DB_REL)):
                    removed_dconf = True

    if _is_live_linux_root(root_dir):
        if removed_dconf and not dry_run:
            _run_cmd(["dconf", "update"])
        for unit in MASKED_UNITS:
            if not dry_run:
                _run_cmd(["systemctl", "unmask", unit])
        states = prior_unit_states or {u: "enabled" for u in MANAGED_UNITS}
        for unit, prev_state in states.items():
            if prev_state in ("enabled", "enabled-runtime"):
                if dry_run:
                    notes.append("[DRY-RUN] Would re-enable {}".format(unit))
                else:
                    _run_cmd(["systemctl", "enable", unit])
                    _run_cmd(["systemctl", "start", unit])
                    notes.append("Re-enabled & started {}".format(unit))
    return notes

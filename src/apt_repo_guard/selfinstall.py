"""Install a running single-file release as a system command (Python 3.6+ stdlib, zero leftovers)."""

import os
import re
import shutil
from typing import Dict, List, Optional, Tuple

BUNDLE_MARKER = "SINGLE-FILE-BUNDLE"
_HEADER_RE = re.compile(BUNDLE_MARKER + r" app=(\S+) version=(\S+) build=(\S+)")


def read_bundle_header(path):
    # type: (str) -> Dict[str, str]
    """Return {'app', 'version', 'build'} from a single-file release header, or {} if not a bundle."""
    try:
        with open(path, "rb") as fh:
            head = fh.read(4096).decode("ascii", errors="replace")
    except OSError:
        return {}
    match = _HEADER_RE.search(head)
    if not match:
        return {}
    return {"app": match.group(1), "version": match.group(2), "build": match.group(3)}


def version_tuple(ver):
    # type: (str) -> Tuple[int, ...]
    core = ver.split("+", 1)[0].split("-", 1)[0]
    parts = []
    for piece in core.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts)


def _legacy_opt_dir(root_dir, app_name, package):
    # type: (str, str, str) -> Optional[str]
    """Old v0.1/v0.2 install.sh layout (/opt/<app>/src/<package>); only returned if it is clearly ours."""
    opt_dir = os.path.join(root_dir, "opt", app_name)
    if os.path.isdir(os.path.join(opt_dir, "src", package)) or os.path.isfile(os.path.join(opt_dir, app_name)):
        return opt_dir
    return None


def inspect_installed(app_name, package, root_dir="/"):
    # type: (str, str, str) -> Dict[str, object]
    target = os.path.join(root_dir, "usr", "local", "bin", app_name)
    deb_target = os.path.join(root_dir, "usr", "bin", app_name)
    info = {"target": target, "exists": False, "layout": "none", "version": ""}  # type: Dict[str, object]
    legacy = _legacy_opt_dir(root_dir, app_name, package)
    if os.path.islink(target) or os.path.isfile(target):
        info["exists"] = True
        header = read_bundle_header(target)
        if header and header.get("app") == app_name and not os.path.islink(target):
            info["layout"] = "single-file"
            info["version"] = header["version"]
        else:
            info["layout"] = "legacy" if legacy else "foreign"
    elif os.path.isfile(deb_target):
        header = read_bundle_header(deb_target)
        if header and header.get("app") == app_name:
            info["target"] = deb_target
            info["exists"] = True
            info["layout"] = "deb"
            info["version"] = header["version"]
    elif legacy:
        info["layout"] = "legacy"
    if info["layout"] == "legacy" and legacy:
        ver_file = os.path.join(legacy, "VERSION")
        if os.path.isfile(ver_file):
            with open(ver_file, "r", encoding="utf-8", errors="replace") as fh:
                info["version"] = fh.read().strip()
    return info


def _atomic_write_bytes(path, data, mode):
    # type: (str, bytes, int) -> None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".apt-repo-guard-new"
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


def install_single_file(
    app_name,
    package,
    bundle_path,
    completion_text,
    root_dir="/",
    dry_run=False,
    desktop_entry_text=None,
):
    # type: (str, str, str, str, str, bool, Optional[str]) -> Dict[str, object]
    """Copy the running single-file release to /usr/local/bin/<app> atomically (+ bash completion & optional menu .desktop).

    Safe to run any number of times: identical bytes -> 'unchanged'; the old v0.1/v0.2 /opt layout is
    migrated (removed only when it is verifiably ours). Windows CRLF damage is repaired on install.
    """
    header = read_bundle_header(bundle_path)
    if header.get("app") != app_name:
        return {"ok": False, "error": "{} is not a {} single-file release.".format(bundle_path, app_name)}

    with open(bundle_path, "rb") as fh:
        data = fh.read().replace(b"\r\n", b"\n")

    before = inspect_installed(app_name, package, root_dir=root_dir)
    target = str(before["target"])
    notes = []  # type: List[str]
    removed = []  # type: List[str]

    unchanged = False
    if before["layout"] == "single-file":
        with open(target, "rb") as fh:
            unchanged = fh.read() == data

    if unchanged:
        action = "unchanged"
    elif before["layout"] == "none":
        action = "installed"
    elif before["layout"] == "single-file" and before["version"]:
        cmp_old, cmp_new = version_tuple(str(before["version"])), version_tuple(header["version"])
        action = "upgraded" if cmp_new > cmp_old else ("downgraded" if cmp_new < cmp_old else "reinstalled")
    elif before["layout"] == "legacy":
        action = "migrated"
    else:
        action = "replaced"

    legacy_dir = _legacy_opt_dir(root_dir, app_name, package)
    comp_dir = os.path.join(root_dir, "etc", "bash_completion.d")
    comp_path = os.path.join(comp_dir, app_name)
    apps_dir = os.path.join(root_dir, "usr", "local", "share", "applications")
    desktop_path = os.path.join(apps_dir, app_name + ".desktop")

    if dry_run:
        if not unchanged:
            notes.append("[DRY-RUN] Would write {} (0755, {} bytes).".format(target, len(data)))
        if legacy_dir:
            notes.append("[DRY-RUN] Would remove legacy {} (old install.sh layout).".format(legacy_dir))
        if os.path.isdir(comp_dir):
            notes.append("[DRY-RUN] Would write bash completion {}.".format(comp_path))
        if desktop_entry_text:
            notes.append("[DRY-RUN] Would write Applications Menu entry {}.".format(desktop_path))
    else:
        if not unchanged:
            if os.path.islink(target):
                os.unlink(target)
            _atomic_write_bytes(target, data, 0o755)
        if legacy_dir:
            shutil.rmtree(legacy_dir)
            removed.append(legacy_dir)
        if os.path.isdir(comp_dir):
            _atomic_write_bytes(comp_path, completion_text.encode("utf-8"), 0o644)
            notes.append("Bash tab completion: {}".format(comp_path))
        if desktop_entry_text:
            _atomic_write_bytes(desktop_path, desktop_entry_text.encode("utf-8"), 0o644)
            notes.append("Applications Menu launcher: {}".format(desktop_path))
            if os.name == "posix" and os.path.realpath(root_dir) == os.path.realpath("/") and shutil.which("update-desktop-database"):
                import subprocess

                try:
                    subprocess.run(
                        ["update-desktop-database", apps_dir],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                        timeout=10,
                    )
                except OSError:
                    pass

    return {
        "ok": True,
        "dry_run": dry_run,
        "action": action,
        "target": target,
        "old_version": before["version"],
        "old_layout": before["layout"],
        "new_version": header["version"],
        "build": header["build"],
        "removed": removed,
        "notes": notes,
    }

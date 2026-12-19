"""SHA-256 verified immutable baseline + step backups, atomic rollback, and 1-command restore (Python 3.6+)."""

import datetime
import hashlib
import json
import os
import shutil
import subprocess
from typing import Dict, List, Optional, Tuple

from .autoupdate import set_autoupdate_on
from .distro import SystemProfile
from .sources import list_apt_source_files

BASELINE_ID = "baseline"


def _sha256_file(path):
    # type: (str) -> str
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _utc_stamp():
    # type: () -> str
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")


def _prune_empty_parents(file_path, stop_dir):
    # type: (str, str) -> None
    stop_real = os.path.realpath(stop_dir)
    cur = os.path.dirname(os.path.realpath(file_path))
    while cur and cur != stop_real and cur.startswith(stop_real + os.sep):
        try:
            if not os.listdir(cur):
                os.rmdir(cur)
                cur = os.path.dirname(cur)
            else:
                break
        except OSError:
            break


class BackupManager(object):
    """Protects an immutable pre-install `baseline` forever — twice-install NEVER overwrites or loses originals!"""

    def __init__(self, root_dir="/", backup_root=None):
        # type: (str, Optional[str]) -> None
        self.root_dir = os.path.realpath(root_dir)
        if backup_root:
            self.backup_root = os.path.realpath(backup_root)
        else:
            self.backup_root = os.path.join(self.root_dir, "var", "backups", "apt-repo-guard")

    def _rel_under_root(self, full_path):
        # type: (str) -> str
        real = os.path.realpath(full_path)
        rel = os.path.relpath(real, self.root_dir)
        return rel.replace("\\", "/")

    def _baseline_dir(self):
        # type: () -> str
        return os.path.join(self.backup_root, BASELINE_ID)

    def _baseline_manifest_path(self):
        # type: () -> str
        return os.path.join(self._baseline_dir(), "manifest.json")

    def has_sealed_baseline(self):
        # type: () -> bool
        mpath = self._baseline_manifest_path()
        if not os.path.isfile(mpath):
            return False
        try:
            with open(mpath, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            return bool(data.get("sealed"))
        except (OSError, ValueError):
            return False

    def _collect_target_files(self):
        # type: () -> List[str]
        targets = list(list_apt_source_files(root_dir=self.root_dir))
        for rel in (
            os.path.join("etc", "apt", "apt.conf.d", "99-apt-repo-guard-no-autoupdate"),
            os.path.join("etc", "apt", "apt.conf.d", "99-apt-repo-guard-tuning"),
            os.path.join("etc", "update-manager", "release-upgrades"),
            os.path.join("etc", "polkit-1", "localauthority", "50-local.d", "99-apt-repo-guard-disable-offline-update.pkla"),
            os.path.join("etc", "polkit-1", "rules.d", "99-apt-repo-guard-disable-offline-update.rules"),
            os.path.join("etc", "dconf", "profile", "user"),
            os.path.join("etc", "dconf", "db", "local.d", "99-apt-repo-guard-no-autoupdate"),
            os.path.join("var", "lib", "dpkg", "arch"),
        ):
            candidate = os.path.join(self.root_dir, rel)
            if os.path.isfile(candidate) and candidate not in targets:
                targets.append(candidate)
        return targets

    def _collect_preexisting_bak_files(self):
        # type: () -> List[str]
        found = []  # type: List[str]
        for rel_dir in (os.path.join("etc", "apt"), os.path.join("etc", "apt", "sources.list.d")):
            full_dir = os.path.join(self.root_dir, rel_dir)
            if not os.path.isdir(full_dir):
                continue
            for name in sorted(os.listdir(full_dir)):
                if name.endswith((".bak", ".save", ".orig")):
                    p = os.path.join(full_dir, name)
                    if os.path.isfile(p):
                        found.append(p)
        return found

    def _populate_snapshot_dir(self, dest, backup_id, label, profile, autoupdate_state, sealed, include_preexisting_baks=False):
        # type: (str, str, str, SystemProfile, Dict[str, object], bool, bool) -> None
        files_dir = os.path.join(dest, "files")
        os.makedirs(files_dir, exist_ok=True)

        backed_up = []  # type: List[Dict[str, str]]
        for src in self._collect_target_files():
            rel_posix = self._rel_under_root(src)
            dst_file = os.path.join(files_dir, *rel_posix.split("/"))
            os.makedirs(os.path.dirname(dst_file), exist_ok=True)
            shutil.copy2(src, dst_file)
            backed_up.append(
                {
                    "rel_path": rel_posix,
                    "orig_path": src,
                    "sha256": _sha256_file(dst_file),
                }
            )

        archived_baks = []  # type: List[str]
        if include_preexisting_baks:
            baks_dir = os.path.join(dest, "preexisting_baks")
            for bak_src in self._collect_preexisting_bak_files():
                rel_posix = self._rel_under_root(bak_src)
                dst_bak = os.path.join(baks_dir, *rel_posix.split("/"))
                os.makedirs(os.path.dirname(dst_bak), exist_ok=True)
                shutil.copy2(bak_src, dst_bak)
                archived_baks.append(rel_posix)

        manifest = {
            "backup_id": backup_id,
            "is_baseline": (backup_id == BASELINE_ID),
            "sealed": bool(sealed),
            "created_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "label": label,
            "profile": profile.to_dict(),
            "autoupdate_before": autoupdate_state,
            "files": backed_up,
            "preexisting_baks": archived_baks,
            "created_files": [],
            "removed_foreign_archs": [],
        }
        self._write_manifest(dest, manifest)

    def ensure_baseline(self, profile, autoupdate_state):
        # type: (SystemProfile, Dict[str, object]) -> Tuple[str, bool]
        """Create immutable `baseline` ONCE on first run; NEVER overwrite an existing sealed baseline!"""
        if self.has_sealed_baseline():
            return BASELINE_ID, False

        dest = self._baseline_dir()
        if os.path.isdir(dest):
            # Previous unsealed aborted baseline: safely remove only unsealed temp baseline before recreating
            shutil.rmtree(dest)
        os.makedirs(self.backup_root, exist_ok=True)
        self._populate_snapshot_dir(
            dest=dest,
            backup_id=BASELINE_ID,
            label="original-pre-install",
            profile=profile,
            autoupdate_state=autoupdate_state,
            sealed=False,
            include_preexisting_baks=True,
        )
        return BASELINE_ID, True

    def seal_baseline(self, created_files, removed_foreign_archs):
        # type: (List[str], List[str]) -> None
        dest = self._baseline_dir()
        mpath = self._baseline_manifest_path()
        with open(mpath, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        manifest["sealed"] = True
        manifest["created_files"] = sorted(set(self._rel_under_root(p) for p in created_files))
        manifest["removed_foreign_archs"] = sorted(set(removed_foreign_archs))
        self._write_manifest(dest, manifest)
        # Lock backed-up original copies read-only on POSIX so nothing can accidentally mutate them
        if os.name == "posix":
            files_dir = os.path.join(dest, "files")
            for dp, _, fns in os.walk(files_dir):
                for fn in fns:
                    try:
                        os.chmod(os.path.join(dp, fn), 0o444)
                    except OSError:
                        pass

    def append_baseline_artifacts(self, created_files, removed_foreign_archs):
        # type: (List[str], List[str]) -> None
        """Record any newly added drop-ins on later runs WITHOUT ever modifying baseline's original files."""
        mpath = self._baseline_manifest_path()
        if not os.path.isfile(mpath):
            return
        with open(mpath, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        orig_rels = set(e["rel_path"] for e in manifest.get("files", []))
        existing_created = set(manifest.get("created_files", []))
        for p in created_files:
            rel = self._rel_under_root(p)
            if rel not in orig_rels:
                existing_created.add(rel)
        existing_arches = set(manifest.get("removed_foreign_archs", []))
        for a in removed_foreign_archs:
            existing_arches.add(a)
        manifest["created_files"] = sorted(existing_created)
        manifest["removed_foreign_archs"] = sorted(existing_arches)
        self._write_manifest(self._baseline_dir(), manifest)

    def discard_unsealed_baseline(self):
        # type: () -> None
        """Clean up an unsealed baseline ONLY when Run #1 itself rolled back before succeeding."""
        if self.has_sealed_baseline():
            return
        dest = self._baseline_dir()
        if os.path.isdir(dest):
            shutil.rmtree(dest)

    def create_backup(self, profile, autoupdate_state, label="step"):
        # type: (SystemProfile, Dict[str, object], str) -> str
        os.makedirs(self.backup_root, exist_ok=True)
        stamp = _utc_stamp()
        backup_id = "{}-{}".format(stamp, label)
        dest = os.path.join(self.backup_root, backup_id)
        suffix = 1
        while os.path.exists(dest):
            backup_id = "{}-{}-{}".format(stamp, label, suffix)
            dest = os.path.join(self.backup_root, backup_id)
            suffix += 1
        self._populate_snapshot_dir(
            dest=dest,
            backup_id=backup_id,
            label=label,
            profile=profile,
            autoupdate_state=autoupdate_state,
            sealed=True,
            include_preexisting_baks=False,
        )
        return backup_id

    @staticmethod
    def _write_manifest(backup_dir, manifest):
        # type: (str, Dict[str, object]) -> None
        path = os.path.join(backup_dir, "manifest.json")
        tmp = path + ".apt-repo-guard-tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(manifest, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)

    def record_post_state(self, backup_id, created_files, removed_foreign_archs):
        # type: (str, List[str], List[str]) -> None
        backup_dir = os.path.join(self.backup_root, backup_id)
        manifest_path = os.path.join(backup_dir, "manifest.json")
        with open(manifest_path, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)
        manifest["created_files"] = [self._rel_under_root(p) for p in created_files]
        manifest["removed_foreign_archs"] = list(removed_foreign_archs)
        self._write_manifest(backup_dir, manifest)

    def list_backups(self):
        # type: () -> List[Dict[str, object]]
        if not os.path.isdir(self.backup_root):
            return []
        baseline_item = None
        others = []  # type: List[Dict[str, object]]
        for name in sorted(os.listdir(self.backup_root), reverse=True):
            mpath = os.path.join(self.backup_root, name, "manifest.json")
            if not os.path.isfile(mpath):
                continue
            try:
                with open(mpath, "r", encoding="utf-8") as fh:
                    data = json.load(fh)
                if name == BASELINE_ID and data.get("sealed"):
                    baseline_item = data
                elif name != BASELINE_ID:
                    others.append(data)
            except (OSError, ValueError):
                continue
        if baseline_item is not None:
            return [baseline_item] + others
        return others

    def restore_backup(self, backup_id=None, archive_baseline_after_restore=True):
        # type: (Optional[str], bool) -> Dict[str, object]
        if backup_id is None:
            backups = self.list_backups()
            if not backups:
                raise FileNotFoundError("No backups found in {}".format(self.backup_root))
            # Always default to the true immutable `baseline` (original pre-install state)!
            if self.has_sealed_baseline():
                backup_id = BASELINE_ID
            else:
                backup_id = str(backups[0]["backup_id"])

        backup_dir = os.path.join(self.backup_root, backup_id)
        mpath = os.path.join(backup_dir, "manifest.json")
        if not os.path.isfile(mpath):
            raise FileNotFoundError("Backup '{}' not found in {}".format(backup_id, self.backup_root))
        with open(mpath, "r", encoding="utf-8") as fh:
            manifest = json.load(fh)

        files_dir = os.path.join(backup_dir, "files")
        restored = []  # type: List[str]
        removed = []  # type: List[str]

        # 1. Verify SHA-256 integrity of every backed-up file BEFORE modifying anything!
        for entry in manifest.get("files", []):
            rel_posix = entry["rel_path"]
            src_copy = os.path.join(files_dir, *rel_posix.split("/"))
            if not os.path.isfile(src_copy):
                raise IOError("Backup corrupted: missing {}".format(src_copy))
            actual_hash = _sha256_file(src_copy)
            if actual_hash != entry["sha256"]:
                raise IOError("Backup SHA-256 mismatch on {}".format(src_copy))

        # 2. Restore original files atomically (ensuring restored target files are normal writable 0644)
        for entry in manifest.get("files", []):
            rel_posix = entry["rel_path"]
            src_copy = os.path.join(files_dir, *rel_posix.split("/"))
            target = os.path.join(self.root_dir, *rel_posix.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp_target = target + ".apt-repo-guard-restore-tmp"
            shutil.copy2(src_copy, tmp_target)
            if os.name == "posix":
                try:
                    os.chmod(tmp_target, 0o644)
                except OSError:
                    pass
            os.replace(tmp_target, target)
            restored.append(target)

        # 3. Delete any drop-in files created by apt-repo-guard across any run & prune empty dirs
        backed_rels = set(e["rel_path"] for e in manifest.get("files", []))
        removed_dconf = False
        etc_root = os.path.join(self.root_dir, "etc")
        for rel_posix in manifest.get("created_files", []):
            if rel_posix in backed_rels:
                continue
            target = os.path.join(self.root_dir, *rel_posix.split("/"))
            if os.path.isfile(target):
                os.remove(target)
                removed.append(target)
                if "dconf" in rel_posix:
                    removed_dconf = True
                _prune_empty_parents(target, etc_root)

        # If we removed our dconf override and local.d has no other files, remove compiled /etc/dconf/db/local
        if removed_dconf:
            dconf_local_d = os.path.join(self.root_dir, "etc", "dconf", "db", "local.d")
            compiled_local = os.path.join(self.root_dir, "etc", "dconf", "db", "local")
            if (not os.path.isdir(dconf_local_d) or not os.listdir(dconf_local_d)) and os.path.isfile(compiled_local):
                os.remove(compiled_local)
                removed.append(compiled_local)
                _prune_empty_parents(compiled_local, etc_root)

        # 4. Restore prior systemd auto-update timers, unmask offline update, and refresh dconf on live Linux
        is_live_linux = os.name == "posix" and self.root_dir == os.path.realpath("/")
        prior_auto = manifest.get("autoupdate_before", {})
        prior_units = prior_auto.get("systemd_units", {}) if isinstance(prior_auto, dict) else {}
        if is_live_linux:
            set_autoupdate_on(root_dir=self.root_dir, prior_unit_states=prior_units or None, dry_run=False)
            for sysctl_cmd in (["systemctl", "daemon-reload"], ["systemctl", "reset-failed"]):
                try:
                    subprocess.run(
                        sysctl_cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                        timeout=15,
                    )
                except OSError:
                    pass
            if removed_dconf:
                try:
                    subprocess.run(
                        ["dconf", "update"],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                        timeout=15,
                    )
                except OSError:
                    pass

        # 5. Re-add any removed foreign arch on live Linux root
        if is_live_linux:
            for arch in manifest.get("removed_foreign_archs", []):
                try:
                    subprocess.run(
                        ["dpkg", "--add-architecture", arch],
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        universal_newlines=True,
                        timeout=15,
                    )
                except OSError:
                    pass

        # 6. Archive restored baseline under a timestamped folder (NEVER deleting any backup!)
        archived_as = ""
        if backup_id == BASELINE_ID and archive_baseline_after_restore and manifest.get("sealed"):
            arch_name = "restored-baseline-{}".format(_utc_stamp())
            arch_dir = os.path.join(self.backup_root, arch_name)
            suffix = 1
            while os.path.exists(arch_dir):
                arch_name = "restored-baseline-{}-{}".format(_utc_stamp(), suffix)
                arch_dir = os.path.join(self.backup_root, arch_name)
                suffix += 1
            os.rename(backup_dir, arch_dir)
            archived_as = arch_name

        return {
            "backup_id": backup_id,
            "archived_as": archived_as,
            "restored_files": restored,
            "removed_created_files": removed,
        }

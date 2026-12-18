"""SHA-256 verified timestamped backups, atomic rollback, and 1-command restore (Python 3.6+)."""

import datetime
import hashlib
import json
import os
import shutil
import subprocess
from typing import Dict, List, Optional

from .autoupdate import set_autoupdate_on
from .distro import SystemProfile
from .sources import list_apt_source_files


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


class BackupManager(object):
    """Creates immutable pre-change backups and supports instant atomic rollback & restore."""

    def __init__(self, root_dir="/", backup_root=None):
        # type: (str, Optional[str]) -> None
        self.root_dir = os.path.realpath(root_dir)
        if backup_root:
            self.backup_root = os.path.realpath(backup_root)
        else:
            self.backup_root = os.path.join(self.root_dir, "var", "backups", "armath-repo-guard")

    def _rel_under_root(self, full_path):
        # type: (str) -> str
        real = os.path.realpath(full_path)
        rel = os.path.relpath(real, self.root_dir)
        return rel.replace("\\", "/")

    def create_backup(self, profile, autoupdate_state, label="apply"):
        # type: (SystemProfile, Dict[str, object], str) -> str
        os.makedirs(self.backup_root, exist_ok=True)
        stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%d-%H%M%S")
        backup_id = "{}-{}".format(stamp, label)
        dest = os.path.join(self.backup_root, backup_id)
        suffix = 1
        while os.path.exists(dest):
            backup_id = "{}-{}-{}".format(stamp, label, suffix)
            dest = os.path.join(self.backup_root, backup_id)
            suffix += 1

        files_dir = os.path.join(dest, "files")
        os.makedirs(files_dir, exist_ok=True)

        targets = list(list_apt_source_files(root_dir=self.root_dir))
        for rel in (
            os.path.join("etc", "apt", "apt.conf.d", "99-armath-no-autoupdate"),
            os.path.join("etc", "apt", "apt.conf.d", "99-armath-apt-tuning"),
            os.path.join("etc", "update-manager", "release-upgrades"),
            os.path.join("etc", "polkit-1", "localauthority", "50-local.d", "99-armath-disable-offline-update.pkla"),
            os.path.join("etc", "polkit-1", "rules.d", "99-armath-disable-offline-update.rules"),
            os.path.join("etc", "dconf", "profile", "user"),
            os.path.join("etc", "dconf", "db", "local.d", "99-armath-no-autoupdate"),
            os.path.join("var", "lib", "dpkg", "arch"),
        ):
            candidate = os.path.join(self.root_dir, rel)
            if os.path.isfile(candidate) and candidate not in targets:
                targets.append(candidate)

        backed_up = []  # type: List[Dict[str, str]]
        for src in targets:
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

        manifest = {
            "backup_id": backup_id,
            "created_utc": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "label": label,
            "profile": profile.to_dict(),
            "autoupdate_before": autoupdate_state,
            "files": backed_up,
            "created_files": [],
            "removed_foreign_archs": [],
        }
        self._write_manifest(dest, manifest)
        return backup_id

    @staticmethod
    def _write_manifest(backup_dir, manifest):
        # type: (str, Dict[str, object]) -> None
        path = os.path.join(backup_dir, "manifest.json")
        tmp = path + ".armath-tmp"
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
        items = []  # type: List[Dict[str, object]]
        for name in sorted(os.listdir(self.backup_root), reverse=True):
            mpath = os.path.join(self.backup_root, name, "manifest.json")
            if os.path.isfile(mpath):
                try:
                    with open(mpath, "r", encoding="utf-8") as fh:
                        items.append(json.load(fh))
                except (OSError, ValueError):
                    continue
        return items

    def restore_backup(self, backup_id=None):
        # type: (Optional[str]) -> Dict[str, object]
        backups = self.list_backups()
        if not backups:
            raise FileNotFoundError("No backups found in {}".format(self.backup_root))
        if backup_id is None:
            manifest = backups[0]
            backup_id = str(manifest["backup_id"])
        else:
            mpath = os.path.join(self.backup_root, backup_id, "manifest.json")
            if not os.path.isfile(mpath):
                raise FileNotFoundError("Backup '{}' not found in {}".format(backup_id, self.backup_root))
            with open(mpath, "r", encoding="utf-8") as fh:
                manifest = json.load(fh)

        backup_dir = os.path.join(self.backup_root, backup_id)
        files_dir = os.path.join(backup_dir, "files")
        restored = []  # type: List[str]
        removed = []  # type: List[str]

        # 1. Verify integrity of every backed-up file BEFORE restoring anything!
        for entry in manifest.get("files", []):
            rel_posix = entry["rel_path"]
            src_copy = os.path.join(files_dir, *rel_posix.split("/"))
            if not os.path.isfile(src_copy):
                raise IOError("Backup corrupted: missing {}".format(src_copy))
            actual_hash = _sha256_file(src_copy)
            if actual_hash != entry["sha256"]:
                raise IOError("Backup SHA-256 mismatch on {}".format(src_copy))

        # 2. Restore original files atomically
        for entry in manifest.get("files", []):
            rel_posix = entry["rel_path"]
            src_copy = os.path.join(files_dir, *rel_posix.split("/"))
            target = os.path.join(self.root_dir, *rel_posix.split("/"))
            os.makedirs(os.path.dirname(target), exist_ok=True)
            tmp_target = target + ".armath-restore-tmp"
            shutil.copy2(src_copy, tmp_target)
            os.replace(tmp_target, target)
            restored.append(target)

        # 3. Delete any drop-in files that were newly created by armath-repo-guard
        backed_rels = set(e["rel_path"] for e in manifest.get("files", []))
        for rel_posix in manifest.get("created_files", []):
            if rel_posix in backed_rels:
                continue
            target = os.path.join(self.root_dir, *rel_posix.split("/"))
            if os.path.isfile(target):
                os.remove(target)
                removed.append(target)

        # 4. Restore prior systemd auto-update timers on live Linux root
        prior_auto = manifest.get("autoupdate_before", {})
        prior_units = prior_auto.get("systemd_units", {}) if isinstance(prior_auto, dict) else {}
        if prior_units:
            set_autoupdate_on(root_dir=self.root_dir, prior_unit_states=prior_units, dry_run=False)

        # 5. Re-add any removed foreign arch on live Linux root
        is_live_linux = os.name == "posix" and self.root_dir == os.path.realpath("/")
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

        return {
            "backup_id": backup_id,
            "restored_files": restored,
            "removed_created_files": removed,
        }

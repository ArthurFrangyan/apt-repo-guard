"""Command-line interface for armath-repo-guard (Python 3.6+ stdlib, zero PYTHONPATH)."""

import argparse
import os
import shutil
import subprocess
import sys
from typing import Callable, Dict, List, Optional, Tuple

from . import __version__
from .autoupdate import (
    autoupdate_needs_changes,
    inspect_autoupdate_state,
    set_autoupdate_off,
    set_autoupdate_on,
)
from .backup import BASELINE_ID, BackupManager
from .distro import SystemProfile, detect_system_profile
from .locks import inspect_apt_locks, wait_for_apt_locks
from .probe import ProbeResult, probe_apt_repo
from .sources import (
    RepairPlan,
    apply_source_plan,
    apt_tuning_needs_changes,
    classify_apt_update_output,
    parse_sources_files,
    plan_repo_repairs,
    write_apt_tuning_config,
)


def _is_live_linux_root(root_dir):
    # type: (str) -> bool
    return os.name == "posix" and os.path.realpath(root_dir) == os.path.realpath("/")


def _require_root_if_live(root_dir, dry_run):
    # type: (str, bool) -> Optional[str]
    if dry_run or not _is_live_linux_root(root_dir):
        return None
    if hasattr(os, "geteuid") and os.geteuid() != 0:
        return "This action modifies /etc/apt and systemd timers. Please re-run with sudo."
    return None


def run_apt_update_verify():
    # type: () -> Tuple[int, str]
    """Run apt-get update --allow-releaseinfo-change (fallback to plain apt-get update) and capture output."""
    cmd = ["apt-get", "update", "--allow-releaseinfo-change"]
    try:
        proc = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            universal_newlines=True,
            timeout=120,
        )
        out = proc.stdout or ""
        if proc.returncode != 0 and "not understood" in out.lower():
            proc = subprocess.run(
                ["apt-get", "update"],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                timeout=120,
            )
            out = proc.stdout or ""
        return proc.returncode, out
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def _print_plan_summary(profile, plan, auto_state, locks):
    # type: (SystemProfile, RepairPlan, Dict[str, object], List[Tuple[str, str]]) -> None
    print("=== Armath Repo Guard v{} — System Report ===".format(__version__))
    print("OS         : {} (id={}, version={}, codename={})".format(
        profile.pretty_name, profile.distro_id, profile.version_id or "?", profile.codename or "?"
    ))
    print("Arch       : primary={}, foreign={}".format(
        profile.primary_arch or "?",
        ", ".join(profile.foreign_archs) if profile.foreign_archs else "none",
    ))
    print("IPv6 route : {}".format("yes" if profile.has_ipv6_default_route else "no (will prefer IPv4)"))
    print("Clock year : {}{}".format(
        profile.clock_year, " [WARNING: looks behind real date!]" if profile.clock_looks_wrong else " [OK]"
    ))
    if profile.browsers:
        b_list = ", ".join("{}={}".format(k, v) for k, v in sorted(profile.browsers.items()))
        print("Browsers   : {} (untouched)".format(b_list))
    print("APT Locks  : {}".format(
        ", ".join("{} ({})".format(p, h) for p, h in locks) if locks else "none (clear)"
    ))
    print("Auto-Update: 99-armath-no-autoupdate={}, shutdown-block={}, staged-shutdown-update={}, Prompt={}".format(
        "present (OFF)" if auto_state.get("no_autoupdate_conf_exists") else "absent",
        "ON" if auto_state.get("polkit_shutdown_block_active") else "off",
        "YES (stuck!)" if auto_state.get("staged_offline_update") else "no",
        auto_state.get("release_upgrades_prompt") or "n/a",
    ))
    print("")
    print("--- Repository Live Probe Plan ({} active line(s)) ---".format(len(plan.actions)))
    for act in plan.actions:
        tag = act.action.upper()
        print("[{:12s}] {}:{}  {} {}".format(
            tag, os.path.basename(act.entry.file_path), act.entry.line_no, act.entry.uri, act.entry.suite
        ))
        print("               Reason: {}".format(act.reason))
        if act.action in ("rewrite_url", "disable_line", "pin_arch"):
            print("               New   : {}".format(act.new_line))
    if plan.remove_foreign_archs:
        print("\n[SAFE CLEAN  ] Unused bogus foreign arch(es) to remove: {}".format(
            ", ".join(plan.remove_foreign_archs)
        ))
    if plan.warnings:
        print("\n--- Warnings ---")
        for w in plan.warnings:
            print("  * {}".format(w))


def execute_apply(
    root_dir="/",
    backup_root=None,
    dry_run=False,
    disable_dead_ppas=False,
    skip_apt_verify=False,
    timeout=5.0,
    do_repos=True,
    do_autoupdate_off=True,
    force_autoupdate=False,
    probe_fn=probe_apt_repo,
    candidate_map=None,
    apt_verify_fn=run_apt_update_verify,
):
    # type: (str, Optional[str], bool, bool, bool, float, bool, bool, bool, Callable[..., ProbeResult], Optional[Dict[str, str]], Callable[[], Tuple[int, str]]) -> Dict[str, object]
    """Transactional apply with pre-change SHA-256 backup and automatic rollback on verify failure."""
    profile = detect_system_profile(root_dir=root_dir)
    auto_state = inspect_autoupdate_state(root_dir=root_dir)
    locks = inspect_apt_locks(root_dir=root_dir)

    if not dry_run and locks:
        ok_lock, still_held = wait_for_apt_locks(timeout_sec=180, root_dir=root_dir)
        if not ok_lock:
            return {
                "ok": False,
                "rolled_back": False,
                "error": "Timed out waiting for dpkg/apt locks: {}".format(still_held),
            }

    entries = parse_sources_files(root_dir=root_dir) if do_repos else []
    plan = (
        plan_repo_repairs(
            entries=entries,
            profile=profile,
            probe_fn=probe_fn,
            disable_dead_ppas=disable_dead_ppas,
            candidate_map=candidate_map,
            timeout=timeout,
        )
        if do_repos
        else RepairPlan()
    )

    if dry_run:
        return {
            "ok": True,
            "dry_run": True,
            "profile": profile,
            "plan": plan,
            "auto_state": auto_state,
            "locks": locks,
        }

    bm = BackupManager(root_dir=root_dir, backup_root=backup_root)

    # Smart idempotency check: if already configured with a sealed original baseline & 0 changes needed,
    # NEVER create redundant backups or overwrite anything!
    will_apply_autoupdate = bool(do_autoupdate_off and (profile.distro_id == "ubuntu" or force_autoupdate))
    repos_need_work = bool(
        do_repos
        and not plan.offline_detected
        and (
            plan.has_source_edits
            or bool(plan.remove_foreign_archs)
            or apt_tuning_needs_changes(plan, root_dir=root_dir)
        )
    )
    auto_needs_work = bool(will_apply_autoupdate and autoupdate_needs_changes(root_dir=root_dir))

    if bm.has_sealed_baseline() and not repos_need_work and not auto_needs_work:
        notes_noop = [
            "Already configured (0 changes needed) — original immutable '{}' backup preserved untouched.".format(
                BASELINE_ID
            )
        ]
        if do_autoupdate_off and not will_apply_autoupdate:
            notes_noop.append(
                "Skipped auto-update/shutdown-update block on '{}' (Ubuntu-only by default; pass --autoupdate-all-distros or `autoupdate off --force` to override).".format(
                    profile.distro_id
                )
            )
        return {
            "ok": True,
            "already_converged": True,
            "rolled_back": False,
            "backup_id": BASELINE_ID,
            "profile": profile,
            "plan": plan,
            "modified_files": [],
            "created_files": [],
            "removed_foreign_archs": [],
            "notes": notes_noop,
            "apt_rc": 0,
            "apt_output": "",
            "findings": [],
        }

    # Ensure immutable `baseline` exists ONCE (NEVER overwritten on 2nd/3rd install!), plus per-step rollback copy
    _, created_new_baseline = bm.ensure_baseline(profile=profile, autoupdate_state=auto_state)
    step_backup_id = (
        BASELINE_ID
        if created_new_baseline
        else bm.create_backup(profile=profile, autoupdate_state=auto_state, label="step")
    )

    created_files = []  # type: List[str]
    removed_arches = []  # type: List[str]
    modified_files = []  # type: List[str]
    notes = []  # type: List[str]

    if do_repos and not plan.offline_detected:
        modified_files = apply_source_plan(plan)
        if apt_tuning_needs_changes(plan, root_dir=root_dir):
            tuning_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", "99-armath-apt-tuning")
            tuning_existed = os.path.isfile(tuning_path)
            write_apt_tuning_config(plan, root_dir=root_dir)
            if not tuning_existed:
                created_files.append(tuning_path)

        if _is_live_linux_root(root_dir):
            for arch in plan.remove_foreign_archs:
                proc = subprocess.run(
                    ["dpkg", "--remove-architecture", arch],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    timeout=15,
                )
                if proc.returncode == 0:
                    removed_arches.append(arch)
                    notes.append("Removed unused bogus foreign architecture '{}'".format(arch))
                else:
                    notes.append("Skipped removing foreign arch '{}': {}".format(arch, proc.stderr.strip()))

    if do_autoupdate_off:
        if will_apply_autoupdate:
            auto_notes, auto_created = set_autoupdate_off(root_dir=root_dir, dry_run=False)
            notes.extend(auto_notes)
            created_files.extend(auto_created)
        else:
            notes.append(
                "Skipped auto-update/shutdown-update block on '{}' (Ubuntu-only by default; pass --autoupdate-all-distros or `autoupdate off --force` to override).".format(
                    profile.distro_id
                )
            )

    if not created_new_baseline:
        bm.record_post_state(step_backup_id, created_files=created_files, removed_foreign_archs=removed_arches)
    else:
        bm.record_post_state(BASELINE_ID, created_files=created_files, removed_foreign_archs=removed_arches)

    # Transactional post-apply verification & automatic rollback on fatal apt-get update error!
    apt_rc = 0
    apt_out = ""
    findings = []  # type: List[Dict[str, str]]
    rolled_back = False
    should_verify = do_repos and not plan.offline_detected and not skip_apt_verify and (
        _is_live_linux_root(root_dir) or apt_verify_fn is not run_apt_update_verify
    )

    if should_verify:
        apt_rc, apt_out = apt_verify_fn()
        findings = classify_apt_update_output(apt_out)
        if apt_rc != 0:
            bm.restore_backup(backup_id=step_backup_id, archive_baseline_after_restore=False)
            if created_new_baseline:
                bm.discard_unsealed_baseline()
            rolled_back = True
            return {
                "ok": False,
                "rolled_back": True,
                "backup_id": step_backup_id,
                "profile": profile,
                "plan": plan,
                "apt_rc": apt_rc,
                "apt_output": apt_out,
                "findings": findings,
                "error": "Verification `apt-get update` failed (exit {}); AUTOMATICALLY ROLLED BACK to backup '{}'.".format(
                    apt_rc, step_backup_id
                ),
            }

    if created_new_baseline:
        bm.seal_baseline(created_files=created_files, removed_foreign_archs=removed_arches)
    else:
        bm.append_baseline_artifacts(created_files=created_files, removed_foreign_archs=removed_arches)

    return {
        "ok": True,
        "already_converged": False,
        "rolled_back": rolled_back,
        "backup_id": BASELINE_ID if created_new_baseline else step_backup_id,
        "baseline_preserved": True,
        "profile": profile,
        "plan": plan,
        "modified_files": modified_files,
        "created_files": created_files,
        "removed_foreign_archs": removed_arches,
        "notes": notes,
        "apt_rc": apt_rc,
        "apt_output": apt_out,
        "findings": findings,
    }


def _cmd_diagnose(args):
    # type: (argparse.Namespace) -> int
    profile = detect_system_profile(root_dir=args.root)
    auto_state = inspect_autoupdate_state(root_dir=args.root)
    locks = inspect_apt_locks(root_dir=args.root)
    entries = parse_sources_files(root_dir=args.root)
    plan = plan_repo_repairs(
        entries=entries,
        profile=profile,
        disable_dead_ppas=args.disable_dead_ppas,
        timeout=args.timeout,
    )
    _print_plan_summary(profile, plan, auto_state, locks)

    if args.check_apt_output and _is_live_linux_root(args.root):
        print("\n--- Live Read-Only `apt-get update` Classification ---")
        rc, out = run_apt_update_verify()
        findings = classify_apt_update_output(out)
        print("Exit code: {}".format(rc))
        if findings:
            for item in findings:
                print("  [{}] {} -> {}".format(item["severity"].upper(), item["summary"], item["hint"]))
        elif rc == 0:
            print("  [OK] apt-get update succeeded cleanly with zero recognized warnings/errors.")
        else:
            print("  Raw output tail:\n{}".format("\n".join(out.splitlines()[-15:])))

    print("\n(Read-only diagnose complete — ZERO files were modified.)")
    return 0


def _cmd_apply_or_fix(args, do_repos, do_autoupdate_off):
    # type: (argparse.Namespace, bool, bool) -> int
    err = _require_root_if_live(args.root, args.dry_run)
    if err:
        sys.stderr.write("ERROR: {}\n".format(err))
        return 1

    res = execute_apply(
        root_dir=args.root,
        backup_root=args.backup_dir,
        dry_run=args.dry_run,
        disable_dead_ppas=getattr(args, "disable_dead_ppas", False),
        skip_apt_verify=getattr(args, "skip_apt_verify", False),
        timeout=getattr(args, "timeout", 5.0),
        do_repos=do_repos,
        do_autoupdate_off=do_autoupdate_off,
        force_autoupdate=getattr(args, "autoupdate_all_distros", False) or getattr(args, "force", False),
    )
    if res.get("dry_run"):
        _print_plan_summary(res["profile"], res["plan"], res["auto_state"], res["locks"])
        print("\n(Dry-run complete — ZERO files were modified.)")
        return 0

    if not res.get("ok"):
        sys.stderr.write("ERROR: {}\n".format(res.get("error", "Apply failed")))
        for item in res.get("findings", []):
            sys.stderr.write("  [{}] {} -> {}\n".format(item["severity"].upper(), item["summary"], item["hint"]))
        return 1

    print("Backup saved: {}".format(res["backup_id"]))
    if res.get("modified_files"):
        print("Updated files: {}".format(", ".join(res["modified_files"])))
    for note in res.get("notes", []):
        print("  * {}".format(note))
    for item in res.get("findings", []):
        print("  [{}] {} -> {}".format(item["severity"].upper(), item["summary"], item["hint"]))
    print("OK: Completed safely. Undo anytime with `sudo armath-repo-guard restore`.")
    return 0


def _cmd_autoupdate(args):
    # type: (argparse.Namespace) -> int
    if args.mode == "status":
        state = inspect_autoupdate_state(root_dir=args.root)
        print("99-armath-no-autoupdate  : {}".format("OFF (active)" if state["no_autoupdate_conf_exists"] else "absent"))
        print("Polkit shutdown blocker  : {}".format("active (blocked)" if state["polkit_shutdown_block_active"] else "absent"))
        print("GNOME dconf blocker      : {}".format("active (no download)" if state["dconf_no_autoupdate_exists"] else "absent"))
        print("Staged shutdown update   : {}".format("YES (stuck markers found!)" if state["staged_offline_update"] else "none"))
        print("release-upgrades Prompt  : {}".format(state["release_upgrades_prompt"] or "n/a"))
        units = state.get("systemd_units", {})
        if isinstance(units, dict) and units:
            for unit, st in sorted(units.items()):
                print("  {:<32s}: {}".format(unit, st))
        return 0

    err = _require_root_if_live(args.root, args.dry_run)
    if err:
        sys.stderr.write("ERROR: {}\n".format(err))
        return 1

    if args.mode == "off":
        profile = detect_system_profile(root_dir=args.root)
        if profile.distro_id != "ubuntu" and not args.force:
            print("No changes made: auto-update & shutdown-update blocking is Ubuntu-only by default (detected '{}'). Pass `--force` to apply on non-Ubuntu.".format(profile.distro_id))
            return 0
        return _cmd_apply_or_fix(args, do_repos=False, do_autoupdate_off=True)

    notes = set_autoupdate_on(root_dir=args.root, dry_run=args.dry_run)
    for note in notes:
        print("  * {}".format(note))
    return 0


def _cmd_protect(args):
    # type: (argparse.Namespace) -> int
    profile = detect_system_profile(root_dir=args.root)
    print("Detected installed browsers:")
    if profile.browsers:
        for pkg, ver in sorted(profile.browsers.items()):
            print("  * {} = {}".format(pkg, ver))
    else:
        print("  (none detected via dpkg on this host)")

    if not args.hold and not args.unhold:
        print("\nNote: Package freezing (`apt-mark hold`) is OFF by default so future library installs are not blocked.")
        print("Pass `--hold <pkg>` only if you explicitly want to freeze a package version.")
        return 0

    err = _require_root_if_live(args.root, False)
    if err:
        sys.stderr.write("ERROR: {}\n".format(err))
        return 1

    for pkg in args.hold:
        proc = subprocess.run(
            ["apt-mark", "hold", pkg],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=15,
        )
        print((proc.stdout or proc.stderr).strip())
    for pkg in args.unhold:
        proc = subprocess.run(
            ["apt-mark", "unhold", pkg],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
            timeout=15,
        )
        print((proc.stdout or proc.stderr).strip())
    return 0


def _cmd_restore(args):
    # type: (argparse.Namespace) -> int
    bm = BackupManager(root_dir=args.root, backup_root=args.backup_dir)
    if args.list:
        items = bm.list_backups()
        if not items:
            print("No backups found in {}".format(bm.backup_root))
            return 0
        for item in items:
            tag = " [ORIGINAL PRE-INSTALL]" if item.get("is_baseline") else ""
            print("{}{}  ({})  files={}".format(
                item.get("backup_id"), tag, item.get("created_utc"), len(item.get("files", []))
            ))
        return 0

    err = _require_root_if_live(args.root, False)
    if err:
        sys.stderr.write("ERROR: {}\n".format(err))
        return 1

    try:
        res = bm.restore_backup(backup_id=args.backup_id)
    except (FileNotFoundError, IOError) as exc:
        sys.stderr.write("ERROR: {}\n".format(exc))
        return 1
    print("Restored backup '{}' ({} files restored, {} drop-ins removed).".format(
        res["backup_id"], len(res["restored_files"]), len(res["removed_created_files"])
    ))
    return 0


def execute_uninstall(root_dir="/", backup_root=None, purge_backups=False, dry_run=False):
    # type: (str, Optional[str], bool, bool) -> Dict[str, object]
    """Restore active baseline (if any) and cleanly remove installed /opt and /usr/local/bin files."""
    bm = BackupManager(root_dir=root_dir, backup_root=backup_root)
    notes = []  # type: List[str]
    removed = []  # type: List[str]

    if bm.has_sealed_baseline():
        if dry_run:
            notes.append("[DRY-RUN] Would restore sealed '{}' baseline before uninstalling.".format(BASELINE_ID))
        else:
            res = bm.restore_backup(backup_id=BASELINE_ID)
            notes.append("Restored original pre-install baseline (archived at {}).".format(res.get("archived_as") or "backup dir"))

    for rel in (
        os.path.join("usr", "local", "bin", "armath-repo-guard"),
        os.path.join("opt", "armath-repo-guard"),
    ):
        target = os.path.join(root_dir, rel)
        if os.path.islink(target) or os.path.isfile(target):
            if dry_run:
                notes.append("[DRY-RUN] Would remove {}".format(target))
            else:
                os.unlink(target)
                removed.append(target)
        elif os.path.isdir(target):
            if dry_run:
                notes.append("[DRY-RUN] Would remove directory {}".format(target))
            else:
                shutil.rmtree(target)
                removed.append(target)

    if purge_backups and os.path.isdir(bm.backup_root):
        if dry_run:
            notes.append("[DRY-RUN] Would purge backups at {}".format(bm.backup_root))
        else:
            shutil.rmtree(bm.backup_root)
            removed.append(bm.backup_root)
            notes.append("Purged backup archive directory (--purge-backups requested).")
    elif os.path.isdir(bm.backup_root):
        notes.append("Kept archived backups safely at {} (pass --purge-backups to delete them too).".format(bm.backup_root))

    return {"ok": True, "dry_run": dry_run, "removed": removed, "notes": notes}


def _cmd_uninstall(args):
    # type: (argparse.Namespace) -> int
    err = _require_root_if_live(args.root, args.dry_run)
    if err:
        sys.stderr.write("ERROR: {}\n".format(err))
        return 1
    res = execute_uninstall(
        root_dir=args.root,
        backup_root=args.backup_dir,
        purge_backups=args.purge_backups,
        dry_run=args.dry_run,
    )
    for p in res.get("removed", []):
        print("  removed: {}".format(p))
    for n in res.get("notes", []):
        print("  * {}".format(n))
    print("OK: armath-repo-guard uninstalled cleanly.")
    return 0


def build_parser():
    # type: () -> argparse.ArgumentParser
    parser = argparse.ArgumentParser(
        prog="armath-repo-guard",
        description="Safe, live-probed EOL Linux APT mirror repair & reversible auto-update guard.",
    )
    parser.add_argument("--version", action="version", version="armath-repo-guard {}".format(__version__))
    sub = parser.add_subparsers(dest="command")

    def _add_common(p):
        p.add_argument("--root", default="/", help="System root directory (default: /).")
        p.add_argument("--backup-dir", default=None, help="Custom backup folder path.")

    p_diag = sub.add_parser("diagnose", help="Read-only inspection of OS, mirrors, locks, and auto-updates.")
    _add_common(p_diag)
    p_diag.add_argument("--disable-dead-ppas", action="store_true", help="Preview disabling HTTP 404 third-party PPAs.")
    p_diag.add_argument("--check-apt-output", action="store_true", help="Also run & classify live `apt-get update` output.")
    p_diag.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_fix = sub.add_parser("fix-repos", help="Backup & repair only verified broken APT mirrors with auto-rollback.")
    _add_common(p_fix)
    p_fix.add_argument("--dry-run", action="store_true", help="Show exact changes without writing any file.")
    p_fix.add_argument("--disable-dead-ppas", action="store_true", help="Also comment out HTTP 404 third-party PPAs.")
    p_fix.add_argument("--skip-apt-verify", action="store_true", help="Skip post-apply `apt-get update` check.")
    p_fix.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_apply = sub.add_parser("apply", help="Full safe run: backup -> repair verified broken repos -> block Ubuntu auto/shutdown updates -> verify.")
    _add_common(p_apply)
    p_apply.add_argument("--dry-run", action="store_true", help="Preview full plan without writing any file.")
    p_apply.add_argument("--disable-dead-ppas", action="store_true", help="Also comment out HTTP 404 third-party PPAs.")
    p_apply.add_argument("--autoupdate-all-distros", action="store_true", help="Also disable auto-updates on non-Ubuntu systems (Ubuntu-only by default).")
    p_apply.add_argument("--skip-apt-verify", action="store_true", help="Skip post-apply `apt-get update` check.")
    p_apply.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_auto = sub.add_parser("autoupdate", help="Turn Ubuntu background & shutdown updates off, on, or check status.")
    p_auto.add_argument("mode", choices=["off", "on", "status"])
    _add_common(p_auto)
    p_auto.add_argument("--force", action="store_true", help="Allow applying on non-Ubuntu distros.")
    p_auto.add_argument("--dry-run", action="store_true", help="Preview without modifying files or timers.")

    p_prot = sub.add_parser("protect", help="Inspect browser versions or optionally freeze/unfreeze packages.")
    _add_common(p_prot)
    p_prot.add_argument("--hold", nargs="+", default=[], help="Optional package name(s) to freeze via apt-mark hold.")
    p_prot.add_argument("--unhold", nargs="+", default=[], help="Package name(s) to unfreeze via apt-mark unhold.")

    p_rest = sub.add_parser("restore", help="Restore the original baseline (or a named step backup) cleanly.")
    p_rest.add_argument("backup_id", nargs="?", default=None, help="Backup ID (omit to restore original baseline).")
    p_rest.add_argument("--list", action="store_true", help="List available backups.")
    _add_common(p_rest)

    p_un = sub.add_parser("uninstall", help="Restore active baseline and remove installed /opt and /usr/local/bin CLI files.")
    p_un.add_argument("--purge-backups", action="store_true", help="Also delete archived /var/backups/armath-repo-guard folder.")
    p_un.add_argument("--dry-run", action="store_true", help="Preview uninstall without removing anything.")
    _add_common(p_un)

    return parser


def main(argv=None):
    # type: (Optional[List[str]]) -> int
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "diagnose":
        return _cmd_diagnose(args)
    if args.command == "fix-repos":
        return _cmd_apply_or_fix(args, do_repos=True, do_autoupdate_off=False)
    if args.command == "apply":
        return _cmd_apply_or_fix(args, do_repos=True, do_autoupdate_off=True)
    if args.command == "autoupdate":
        return _cmd_autoupdate(args)
    if args.command == "protect":
        return _cmd_protect(args)
    if args.command == "restore":
        return _cmd_restore(args)
    if args.command == "uninstall":
        return _cmd_uninstall(args)
    parser.print_help()
    return 0

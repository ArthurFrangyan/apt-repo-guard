"""Best-practice POSIX/TUI CLI for apt-repo-guard (Python 3.6+ stdlib, zero PYTHONPATH)."""

import argparse
import difflib
import json
import os
import shlex
import shutil
import subprocess
import sys
from typing import Callable, Dict, List, Optional, Tuple

from . import BUNDLE_PATH, __version__
from .autoupdate import (
    autoupdate_needs_changes,
    inspect_autoupdate_state,
    set_autoupdate_off,
    set_autoupdate_on,
)
from .backup import BASELINE_ID, BackupManager
from .distro import SystemProfile, detect_system_profile
from .i18n import render_menu_desktop_entry
from .locks import inspect_apt_locks, wait_for_apt_locks
from .probe import ProbeResult, probe_apt_repo
from .selfinstall import inspect_installed, install_single_file, version_tuple
from .sources import (
    RepairPlan,
    apply_source_plan,
    apt_tuning_needs_changes,
    classify_apt_update_output,
    parse_sources_files,
    plan_repo_repairs,
    write_apt_tuning_config,
)
from .tui import (
    EXIT_ERROR,
    EXIT_INTERRUPTED,
    EXIT_OK,
    EXIT_PERMISSION,
    EXIT_PREFLIGHT,
    EXIT_USAGE,
    Console,
    bash_completion_script,
)


def _is_live_linux_root(root_dir):
    # type: (str) -> bool
    return os.name == "posix" and os.path.realpath(root_dir) == os.path.realpath("/")


def _build_sudo_cmd(raw_argv=None, fallback_cmd="apt-repo-guard apply"):
    # type: (Optional[List[str]], str) -> Tuple[List[str], str]
    """Return (exec_argv_without_sudo, copy_paste_sudo_display) preserving exact flags."""
    if raw_argv is not None:
        if BUNDLE_PATH and os.path.isfile(str(BUNDLE_PATH)):
            exec_cmd = [sys.executable, "-B", str(BUNDLE_PATH)] + list(raw_argv)
            display = "sudo bash {} {}".format(
                shlex.quote(os.path.basename(str(BUNDLE_PATH))),
                " ".join(shlex.quote(a) for a in raw_argv),
            ).strip()
        else:
            prog = os.path.basename(sys.argv[0]) or "apt-repo-guard"
            exec_cmd = [sys.executable, "-B", os.path.realpath(sys.argv[0])] + list(raw_argv)
            display = "sudo {} {}".format(
                shlex.quote(prog),
                " ".join(shlex.quote(a) for a in raw_argv),
            ).strip()
        return exec_cmd, display
    return [], "sudo {}".format(fallback_cmd)


def _require_root_if_live(
    root_dir,
    dry_run,
    cmd_hint="apt-repo-guard apply",
    why="This command edits files under /etc/apt, /etc/polkit-1, /etc/dconf, or systemd timers.",
    supports_dry_run=True,
    raw_argv=None,
    force_non_root=False,
):
    # type: (str, bool, str, str, bool, Optional[List[str]], bool) -> Optional[Tuple[str, str, str, List[str]]]
    if dry_run:
        return None
    if not force_non_root:
        if not _is_live_linux_root(root_dir):
            return None
        if not (hasattr(os, "geteuid") and os.geteuid() != 0):
            return None
    exec_cmd, display = _build_sudo_cmd(raw_argv=raw_argv, fallback_cmd=cmd_hint)
    fix = display
    if supports_dry_run:
        fix += "\n       (Tip: add -n / --dry-run to preview safely without sudo.)"
    return ("Administrator privileges required (not running as root).", why, fix, exec_cmd)


def _enforce_root_or_elevate(
    args,
    con,
    cmd_hint,
    why="This command edits files under /etc/apt, /etc/polkit-1, /etc/dconf, or systemd timers.",
    supports_dry_run=True,
    dry_run=False,
    input_fn=None,
    sudo_runner=None,
    force_non_root=False,
):
    # type: (argparse.Namespace, Console, str, str, bool, bool, Optional[Callable[[str], str]], Optional[Callable[[List[str]], int]], bool) -> Optional[int]
    """Check root privileges upfront. Prints Problem/Why/Fix on stderr; offers 1-key sudo re-run on interactive TTY."""
    raw_argv = getattr(args, "_raw_argv", None)
    perm_err = _require_root_if_live(
        args.root,
        dry_run,
        cmd_hint=cmd_hint,
        why=why,
        supports_dry_run=supports_dry_run,
        raw_argv=raw_argv,
        force_non_root=force_non_root,
    )
    if not perm_err:
        return None
    problem, reason, fix, exec_cmd = perm_err
    con.error_box(problem, reason, fix)

    # Never prompt or block when scripted / piped / --yes / --json!
    can_prompt = (
        (con.interactive or input_fn is not None)
        and not getattr(args, "yes", False)
        and not getattr(args, "json", False)
        and not getattr(args, "quiet", False)
        and bool(exec_cmd)
    )
    sudo_bin = "sudo" if sudo_runner is not None else shutil.which("sudo")
    if can_prompt and sudo_bin:
        if con.confirm("Re-run this command with sudo now?", default_yes=True, assume_yes=False, input_fn=input_fn):
            full = [sudo_bin] + exec_cmd
            if sudo_runner is not None:
                return int(sudo_runner(full))
            try:
                return int(subprocess.run(full).returncode)
            except OSError as exc:
                con.error_box("Failed to run sudo.", str(exc), fix)
                return EXIT_ERROR
    return EXIT_PERMISSION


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


def _make_console(args, stdout=None, stderr=None, stdin=None):
    # type: (argparse.Namespace, Optional[object], Optional[object], Optional[object]) -> Console
    color = "never" if getattr(args, "no_color", False) else getattr(args, "color", "auto")
    return Console(
        color_mode=color,
        quiet=getattr(args, "quiet", False),
        verbose=getattr(args, "verbose", False),
        stdout=stdout,
        stderr=stderr,
        stdin=stdin,
    )


def _print_plan_summary(con, profile, plan, auto_state, locks, baseline_sealed=False):
    # type: (Console, SystemProfile, RepairPlan, Dict[str, object], List[Tuple[str, str]], bool) -> None
    con.banner(
        "APT Repo Guard v{}".format(__version__),
        "Safe EOL APT Mirror Repair & Ubuntu Shutdown-Update Guard",
    )

    clock_val = str(profile.clock_year) + (
        " " + con.badge("WARN", "CLOCK BEHIND") if profile.clock_looks_wrong else " " + con.badge("OK")
    )
    lock_val = (
        con.badge("WARN", "BUSY") + " " + ", ".join("{} ({})".format(p, h) for p, h in locks)
        if locks
        else con.badge("OK", "CLEAR")
    )
    if profile.distro_id == "ubuntu":
        auto_status = (
            con.badge("OK", "BLOCKED")
            if auto_state.get("no_autoupdate_conf_exists") and auto_state.get("polkit_shutdown_block_active")
            else con.badge("WARN", "ACTIVE")
        )
        if auto_state.get("staged_offline_update"):
            auto_status += " " + con.badge("FAIL", "STUCK SHUTDOWN UPDATE")
    else:
        auto_status = con.badge("INFO", "UBUNTU-ONLY (UNTOUCHED)")

    base_val = con.badge("OK", "SEALED") if baseline_sealed else con.badge("INFO", "WILL SEAL ON FIRST APPLY")
    rows = [
        ("System", "{} ({}, {}, {})".format(profile.pretty_name, profile.distro_id, profile.version_id or "?", profile.codename or "?")),
        ("Architecture", "primary={}, foreign={}".format(profile.primary_arch or "?", ", ".join(profile.foreign_archs) if profile.foreign_archs else "none")),
        ("IPv6 Route", "yes" if profile.has_ipv6_default_route else "no (IPv4 preferred)"),
        ("Clock Year", clock_val),
        ("APT Locks", lock_val),
        ("Ubuntu Updates", auto_status),
        ("Original Backup", base_val),
    ]
    if profile.browsers:
        b_list = ", ".join("{}={}".format(k, v) for k, v in sorted(profile.browsers.items()))
        rows.append(("Legacy Browsers", "{} (never modified)".format(b_list)))
    con.kv_table(rows)

    con.section("Repository Live Probe ({} active line(s))".format(len(plan.actions)))
    diffs = []  # type: List[Tuple[str, str, str]]
    for act in plan.actions:
        loc = "{}:{}".format(os.path.basename(act.entry.file_path), act.entry.line_no)
        con.write_out("  {}  {}  {} {}".format(con.badge(act.action), loc, act.entry.uri, act.entry.suite))
        if con.verbose or act.action != "keep":
            con.write_out("               {}".format(con.style(act.reason, con.ANSI_DIM)))
        if act.action in ("rewrite_url", "disable_line", "pin_arch"):
            diffs.append((loc, act.entry.raw_line, act.new_line))

    if diffs:
        con.diff_box("Planned Before {} After Changes".format(con.sym_arrow), diffs)

    if plan.remove_foreign_archs:
        con.write_out("\n  {} Unused bogus foreign arch(es) to remove: {}".format(
            con.badge("CHANGE", "CLEAN"), ", ".join(plan.remove_foreign_archs)
        ))
    if plan.warnings:
        con.section("Warnings")
        for w in plan.warnings:
            con.write_out("  {} {}".format(con.badge("WARN"), w))


def _serialize_diagnose_json(profile, plan, auto_state, locks, baseline_sealed, apt_rc=None, findings=None):
    # type: (SystemProfile, RepairPlan, Dict[str, object], List[Tuple[str, str]], bool, Optional[int], Optional[List[Dict[str, str]]]) -> Dict[str, object]
    return {
        "version": __version__,
        "profile": profile.to_dict(),
        "baseline_sealed": baseline_sealed,
        "locks": [{"path": p, "holder": h} for p, h in locks],
        "autoupdate": auto_state,
        "offline_detected": plan.offline_detected,
        "remove_foreign_archs": list(plan.remove_foreign_archs),
        "warnings": list(plan.warnings),
        "actions": [
            {
                "file": act.entry.file_path,
                "line": act.entry.line_no,
                "uri": act.entry.uri,
                "suite": act.entry.suite,
                "category": act.entry.category,
                "action": act.action,
                "reason": act.reason,
                "old_line": act.entry.raw_line,
                "new_line": act.new_line,
                "probe_status": act.old_probe.status,
            }
            for act in plan.actions
        ],
        "apt_update_rc": apt_rc,
        "apt_findings": list(findings or []),
    }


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
    on_probe_progress=None,
):
    # type: (str, Optional[str], bool, bool, bool, float, bool, bool, bool, Callable[..., ProbeResult], Optional[Dict[str, str]], Callable[[], Tuple[int, str]], Optional[Callable[[int, int, str], None]]) -> Dict[str, object]
    """Transactional apply with immutable pre-install baseline, converged no-op skip, and auto-rollback."""
    profile = detect_system_profile(root_dir=root_dir)
    auto_state = inspect_autoupdate_state(root_dir=root_dir)
    locks = inspect_apt_locks(root_dir=root_dir)

    if not dry_run and locks:
        ok_lock, still_held = wait_for_apt_locks(timeout_sec=180, root_dir=root_dir)
        if not ok_lock:
            return {
                "ok": False,
                "exit_code": EXIT_PREFLIGHT,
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
            on_probe_progress=on_probe_progress,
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
            tuning_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", "99-apt-repo-guard-tuning")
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
                "exit_code": EXIT_ERROR,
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


def execute_uninstall(root_dir="/", backup_root=None, purge_backups=False, dry_run=False):
    # type: (str, Optional[str], bool, bool) -> Dict[str, object]
    """Restore active baseline (if any) and cleanly remove installed /opt, /usr/local/bin, and completion files."""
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
        os.path.join("usr", "local", "bin", "apt-repo-guard"),
        os.path.join("usr", "local", "share", "applications", "apt-repo-guard.desktop"),
        os.path.join("etc", "bash_completion.d", "apt-repo-guard"),
        os.path.join("opt", "apt-repo-guard"),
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

    if not dry_run and _is_live_linux_root(root_dir) and shutil.which("update-desktop-database"):
        apps_dir = os.path.join(root_dir, "usr", "local", "share", "applications")
        if os.path.isdir(apps_dir):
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

    return {"ok": True, "dry_run": dry_run, "removed": removed, "notes": notes}


def _cmd_diagnose(args, con, probe_fn=probe_apt_repo):
    # type: (argparse.Namespace, Console, Callable[..., ProbeResult]) -> int
    profile = detect_system_profile(root_dir=args.root)
    auto_state = inspect_autoupdate_state(root_dir=args.root)
    locks = inspect_apt_locks(root_dir=args.root)
    bm = BackupManager(root_dir=args.root, backup_root=args.backup_dir)
    entries = parse_sources_files(root_dir=args.root)
    plan = plan_repo_repairs(
        entries=entries,
        profile=profile,
        probe_fn=probe_fn,
        disable_dead_ppas=args.disable_dead_ppas,
        timeout=args.timeout,
        on_probe_progress=None if args.json else con.step_progress,
    )
    con.clear_progress()

    apt_rc = None
    findings = []  # type: List[Dict[str, str]]
    apt_out = ""
    apt_skipped_non_root = False
    if args.check_apt_output and _is_live_linux_root(args.root):
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            apt_skipped_non_root = True
        else:
            apt_rc, apt_out = run_apt_update_verify()
            findings = classify_apt_update_output(apt_out)

    if args.json:
        payload = _serialize_diagnose_json(
            profile, plan, auto_state, locks, bm.has_sealed_baseline(), apt_rc=apt_rc, findings=findings
        )
        if apt_skipped_non_root:
            payload["apt_check_skipped_reason"] = "requires_sudo"
        con.stdout.write(json.dumps(payload, indent=2, sort_keys=True) + "\n")  # type: ignore
        return EXIT_OK

    _print_plan_summary(con, profile, plan, auto_state, locks, baseline_sealed=bm.has_sealed_baseline())
    if apt_skipped_non_root:
        con.section("Live `apt-get update` Check")
        con.write_out(
            "  {} Skipped live `apt-get update` (requires sudo). Live HTTP mirror probes above still succeeded.".format(
                con.badge("INFO", "NO SUDO")
            )
        )
        con.write_out("  Tip: run `sudo apt-repo-guard diagnose --check-apt-output` to also classify live APT output.")
    elif apt_rc is not None:
        con.section("Live `apt-get update` Classification (exit {})".format(apt_rc))
        if findings:
            for item in findings:
                con.write_out("  {} {}".format(con.badge(item["severity"]), item["summary"]))
                con.write_out("     {} {}".format(con.style("Fix:", con.ANSI_GREEN), item["hint"]))
        elif apt_rc == 0:
            con.write_out("  {} apt-get update succeeded cleanly with zero warnings/errors.".format(con.badge("OK")))
        else:
            con.write_out("\n".join(apt_out.splitlines()[-12:]))

    con.write_out("")
    con.write_out(con.style("Read-only diagnose complete — ZERO files were modified.", con.ANSI_DIM))
    if plan.has_source_edits or (profile.distro_id == "ubuntu" and autoupdate_needs_changes(root_dir=args.root)):
        con.write_out("Next step: {}".format(con.style("sudo apt-repo-guard apply", con.ANSI_BOLD)))
    return EXIT_OK


def _cmd_apply_or_fix(args, con, do_repos, do_autoupdate_off, input_fn=None, probe_fn=probe_apt_repo, apt_verify_fn=run_apt_update_verify):
    # type: (argparse.Namespace, Console, bool, bool, Optional[Callable[[str], str]], Callable[..., ProbeResult], Callable[[], Tuple[int, str]]) -> int
    cmd_label = "apt-repo-guard {}".format(args.command or "apply")
    perm_rc = _enforce_root_or_elevate(args, con, cmd_hint=cmd_label, dry_run=args.dry_run, input_fn=input_fn)
    if perm_rc is not None:
        return perm_rc

    bm = BackupManager(root_dir=args.root, backup_root=args.backup_dir)
    # Preview plan first so interactive users ALWAYS see Before -> After before confirming!
    preview = execute_apply(
        root_dir=args.root,
        backup_root=args.backup_dir,
        dry_run=True,
        disable_dead_ppas=getattr(args, "disable_dead_ppas", False),
        timeout=getattr(args, "timeout", 5.0),
        do_repos=do_repos,
        do_autoupdate_off=do_autoupdate_off,
        force_autoupdate=getattr(args, "autoupdate_all_distros", False) or getattr(args, "force", False),
        probe_fn=probe_fn,
        on_probe_progress=con.step_progress,
    )
    con.clear_progress()
    _print_plan_summary(
        con,
        preview["profile"],
        preview["plan"],
        preview["auto_state"],
        preview["locks"],
        baseline_sealed=bm.has_sealed_baseline(),
    )

    if args.dry_run:
        con.write_out("\n" + con.style("Dry-run complete — ZERO files were modified.", con.ANSI_DIM))
        return EXIT_OK

    if not con.confirm(
        "\nApply these verified changes (with immutable backup & auto-rollback)?",
        default_yes=True,
        assume_yes=getattr(args, "yes", False),
        input_fn=input_fn,
    ):
        con.write_out("Cancelled — ZERO files were modified.")
        return EXIT_OK

    res = execute_apply(
        root_dir=args.root,
        backup_root=args.backup_dir,
        dry_run=False,
        disable_dead_ppas=getattr(args, "disable_dead_ppas", False),
        skip_apt_verify=getattr(args, "skip_apt_verify", False),
        timeout=getattr(args, "timeout", 5.0),
        do_repos=do_repos,
        do_autoupdate_off=do_autoupdate_off,
        force_autoupdate=getattr(args, "autoupdate_all_distros", False) or getattr(args, "force", False),
        probe_fn=probe_fn,
        apt_verify_fn=apt_verify_fn,
    )

    if not res.get("ok"):
        con.error_box(
            str(res.get("error", "Apply failed")),
            why="Post-apply verification detected a fatal APT error and automatically restored your backup.",
            fix="sudo apt-repo-guard diagnose --check-apt-output",
        )
        for item in res.get("findings", []):
            con.write_err("  {} {} -> {}".format(con.badge(item["severity"]), item["summary"], item["hint"]))
        return int(res.get("exit_code", EXIT_ERROR))

    con.section("Result")
    con.write_out("  {} Backup protected: {}".format(con.badge("OK"), res["backup_id"]))
    if res.get("modified_files"):
        con.write_out("  Updated files: {}".format(", ".join(res["modified_files"])))
    for note in res.get("notes", []):
        con.write_out("  * {}".format(note))
    for item in res.get("findings", []):
        con.write_out("  {} {} -> {}".format(con.badge(item["severity"]), item["summary"], item["hint"]))
    con.write_out("\n  Undo anytime: {}".format(con.style("sudo apt-repo-guard restore", con.ANSI_BOLD)))
    return EXIT_OK


def _cmd_autoupdate(args, con):
    # type: (argparse.Namespace, Console) -> int
    if args.mode == "status":
        state = inspect_autoupdate_state(root_dir=args.root)
        if args.json:
            con.stdout.write(json.dumps(state, indent=2, sort_keys=True) + "\n")  # type: ignore
            return EXIT_OK
        con.banner("Ubuntu Auto-Update & Shutdown-Update Status")
        rows = [
            ("99-apt-repo-guard-no-autoupdate", con.badge("OK", "OFF") if state["no_autoupdate_conf_exists"] else con.badge("WARN", "ABSENT")),
            ("Polkit Shutdown Block", con.badge("OK", "BLOCKED") if state["polkit_shutdown_block_active"] else con.badge("WARN", "ABSENT")),
            ("GNOME dconf Override", con.badge("OK", "NO DOWNLOAD") if state["dconf_no_autoupdate_exists"] else con.badge("WARN", "ABSENT")),
            ("Staged Shutdown Update", con.badge("FAIL", "STUCK MARKERS") if state["staged_offline_update"] else con.badge("OK", "NONE")),
            ("release-upgrades Prompt", str(state["release_upgrades_prompt"] or "n/a")),
        ]
        units = state.get("systemd_units", {})
        if isinstance(units, dict):
            for unit, st in sorted(units.items()):
                rows.append((unit, str(st)))
        con.kv_table(rows)
        return EXIT_OK

    perm_rc = _enforce_root_or_elevate(
        args,
        con,
        cmd_hint="apt-repo-guard autoupdate {}".format(args.mode),
        dry_run=args.dry_run,
    )
    if perm_rc is not None:
        return perm_rc

    if args.mode == "off":
        profile = detect_system_profile(root_dir=args.root)
        if profile.distro_id != "ubuntu" and not args.force:
            con.write_out("{} No changes made: auto-update & shutdown-update blocking is Ubuntu-only by default (detected '{}').".format(
                con.badge("INFO"), profile.distro_id
            ))
            con.write_out("  Pass `--force` if you explicitly want to apply on non-Ubuntu.")
            return EXIT_OK
        return _cmd_apply_or_fix(args, con, do_repos=False, do_autoupdate_off=True)

    notes = set_autoupdate_on(root_dir=args.root, dry_run=args.dry_run)
    for note in notes:
        con.write_out("  * {}".format(note))
    return EXIT_OK


def _cmd_protect(args, con):
    # type: (argparse.Namespace, Console) -> int
    profile = detect_system_profile(root_dir=args.root)
    con.section("Detected Installed Browsers")
    if profile.browsers:
        con.kv_table([(pkg, ver + " (untouched)") for pkg, ver in sorted(profile.browsers.items())])
    else:
        con.write_out("  (none detected via dpkg on this host)")

    if not args.hold and not args.unhold:
        con.write_out("\nNote: Package freezing (`apt-mark hold`) is OFF by default so future library installs are not blocked.")
        con.write_out("Pass `--hold <pkg>` only if you explicitly want to freeze a package version.")
        return EXIT_OK

    perm_rc = _enforce_root_or_elevate(
        args,
        con,
        cmd_hint="apt-repo-guard protect",
        why="Holding or unholding APT packages modifies the dpkg selection database.",
        supports_dry_run=False,
        dry_run=False,
    )
    if perm_rc is not None:
        return perm_rc

    for pkg in args.hold:
        proc = subprocess.run(["apt-mark", "hold", pkg], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=15)
        con.write_out((proc.stdout or proc.stderr).strip())
    for pkg in args.unhold:
        proc = subprocess.run(["apt-mark", "unhold", pkg], stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, timeout=15)
        con.write_out((proc.stdout or proc.stderr).strip())
    return EXIT_OK


def _cmd_restore(args, con, input_fn=None):
    # type: (argparse.Namespace, Console, Optional[Callable[[str], str]]) -> int
    bm = BackupManager(root_dir=args.root, backup_root=args.backup_dir)
    if args.list:
        items = bm.list_backups()
        if args.json:
            con.stdout.write(json.dumps({"backup_root": bm.backup_root, "backups": items}, indent=2, sort_keys=True) + "\n")  # type: ignore
            return EXIT_OK
        con.section("Available Backups ({})".format(bm.backup_root))
        if not items:
            con.write_out("  (none)")
            return EXIT_OK
        for item in items:
            tag = " " + con.badge("OK", "ORIGINAL PRE-INSTALL") if item.get("is_baseline") else ""
            con.write_out("  {}{}  ({})  files={}".format(
                item.get("backup_id"), tag, item.get("created_utc"), len(item.get("files", []))
            ))
        return EXIT_OK

    perm_rc = _enforce_root_or_elevate(
        args,
        con,
        cmd_hint="apt-repo-guard restore",
        why="Restoring writes original APT and update files back into /etc.",
        supports_dry_run=False,
        dry_run=False,
        input_fn=input_fn,
    )
    if perm_rc is not None:
        return perm_rc

    target_id = args.backup_id or (BASELINE_ID if bm.has_sealed_baseline() else "latest")
    if not con.confirm(
        "Restore '{}' backup (original files will be verified by SHA-256 first)?".format(target_id),
        default_yes=True,
        assume_yes=getattr(args, "yes", False),
        input_fn=input_fn,
    ):
        con.write_out("Cancelled — nothing restored.")
        return EXIT_OK

    try:
        res = bm.restore_backup(backup_id=args.backup_id)
    except (FileNotFoundError, IOError) as exc:
        con.error_box(str(exc), why="No matching verified backup was found.", fix="sudo apt-repo-guard restore --list")
        return EXIT_ERROR
    con.write_out("{} Restored '{}' ({} files restored, {} drop-ins removed).".format(
        con.badge("OK"), res["backup_id"], len(res["restored_files"]), len(res["removed_created_files"])
    ))
    return EXIT_OK


def _cmd_uninstall(args, con, input_fn=None):
    # type: (argparse.Namespace, Console, Optional[Callable[[str], str]]) -> int
    perm_rc = _enforce_root_or_elevate(
        args,
        con,
        cmd_hint="apt-repo-guard uninstall",
        why="Uninstalling restores system files under /etc and removes installed CLI files under /usr/local.",
        dry_run=args.dry_run,
        input_fn=input_fn,
    )
    if perm_rc is not None:
        return perm_rc

    if not args.dry_run and not con.confirm(
        "Restore active baseline (if any) and uninstall apt-repo-guard?",
        default_yes=False,
        assume_yes=getattr(args, "yes", False),
        input_fn=input_fn,
    ):
        con.write_out("Cancelled — nothing removed.")
        return EXIT_OK

    res = execute_uninstall(
        root_dir=args.root,
        backup_root=args.backup_dir,
        purge_backups=args.purge_backups,
        dry_run=args.dry_run,
    )
    for p in res.get("removed", []):
        con.write_out("  removed: {}".format(p))
    for n in res.get("notes", []):
        con.write_out("  * {}".format(n))
    con.write_out("{} apt-repo-guard uninstalled cleanly.".format(con.badge("OK")))
    return EXIT_OK


def _cmd_install_cli(args, con, input_fn=None, bundle_path=None):
    # type: (argparse.Namespace, Console, Optional[Callable[[str], str]], Optional[str]) -> int
    bundle = bundle_path or BUNDLE_PATH
    if not bundle:
        con.error_box(
            "`install-cli` works from the single-file release only.",
            "You are running from the source tree, so there is no single file to install yet.",
            "sudo ./install.sh   (builds the single file and installs it)",
        )
        return EXIT_USAGE

    perm_rc = _enforce_root_or_elevate(
        args,
        con,
        cmd_hint="bash {} install-cli".format(os.path.basename(str(bundle))),
        why="Installing writes /usr/local/bin/apt-repo-guard, menu launcher, and /etc/bash_completion.d/.",
        dry_run=args.dry_run,
        input_fn=input_fn,
    )
    if perm_rc is not None:
        return perm_rc

    menu_desktop = render_menu_desktop_entry(__version__)
    preview = install_single_file(
        "apt-repo-guard",
        "apt_repo_guard",
        str(bundle),
        bash_completion_script(),
        root_dir=args.root,
        dry_run=True,
        desktop_entry_text=menu_desktop,
    )
    if not preview.get("ok"):
        con.error_box(str(preview.get("error")), fix="Copy the original apt-repo-guard-v*.sh release file again.")
        return EXIT_ERROR

    con.banner(
        "APT Repo Guard v{} — Install System Command".format(__version__),
        "Copies this single file to /usr/local/bin so you can type `apt-repo-guard` anywhere.",
    )
    current = "not installed"
    if preview["old_layout"] == "single-file":
        current = "v{} (single file)".format(preview["old_version"])
    elif preview["old_layout"] == "legacy":
        current = "v{} (old /opt layout — will be migrated)".format(preview["old_version"] or "?")
    elif preview["old_layout"] == "foreign":
        current = "unknown file (will be replaced)"
    con.kv_table(
        [
            ("Source file", str(bundle)),
            ("Target", str(preview["target"])),
            ("Currently installed", current),
            ("This release", "v{} (build {})".format(preview["new_version"], preview["build"])),
            ("Action", str(preview["action"])),
        ]
    )

    if preview["action"] == "downgraded" and not args.dry_run:
        if not getattr(args, "yes", False) and input_fn is None and not con.interactive:
            con.error_box(
                "Refusing to downgrade v{} -> v{} without confirmation.".format(preview["old_version"], preview["new_version"]),
                "The installed command is newer than this file and no terminal is available to ask.",
                "Re-run with --yes if you really want the older version.",
            )
            return EXIT_ERROR
        if not con.confirm(
            "\nThe installed v{} is NEWER than this v{}. Downgrade anyway?".format(preview["old_version"], preview["new_version"]),
            default_yes=False,
            assume_yes=getattr(args, "yes", False),
            input_fn=input_fn,
        ):
            con.write_out("{} Cancelled — kept the newer installed version.".format(con.badge("SKIP", "CANCELLED")))
            return EXIT_OK

    if args.dry_run:
        for note in preview.get("notes", []):
            con.write_out("  {} {}".format(con.badge("INFO", "PLAN"), note))
        con.write_out("\n{} Dry-run complete — zero files were modified.".format(con.badge("INFO", "DRY-RUN")))
        return EXIT_OK

    res = install_single_file(
        "apt-repo-guard",
        "apt_repo_guard",
        str(bundle),
        bash_completion_script(),
        root_dir=args.root,
        dry_run=False,
        desktop_entry_text=menu_desktop,
    )
    con.write_out("")
    if res["action"] == "unchanged":
        con.write_out("  {} {} is already this exact build.".format(con.badge("OK", "UP-TO-DATE"), res["target"]))
    else:
        con.write_out("  {} {} {}".format(con.badge("OK", str(res["action"]).upper()), res["target"], "(0755)"))
    for path in res.get("removed", []):
        con.write_out("  {} Removed legacy {}".format(con.badge("OK", "CLEANED"), path))
    for note in res.get("notes", []):
        con.write_out("  {} {}".format(con.badge("OK", "DONE"), note))
    con.write_out("\nNext: sudo apt-repo-guard            (interactive menu)")
    con.write_out("      sudo apt-repo-guard diagnose   (read-only check)")
    return EXIT_OK


def _installed_cli_status(root_dir):
    # type: (str) -> Tuple[str, str, bool]
    """Return (status_line, install_menu_label, recommend_install) based on /usr/local/bin state."""
    info = inspect_installed("apt-repo-guard", "apt_repo_guard", root_dir=root_dir)
    layout = str(info.get("layout", "none"))
    old_ver = str(info.get("version", ""))
    if layout == "deb":
        return (
            "Installed via .deb package (v{})".format(old_ver or __version__),
            "Install standalone copy to /usr/local/bin (optional)",
            False,
        )
    if layout == "none":
        return (
            "Not installed",
            "Install `apt-repo-guard` v{} system command (recommended)".format(__version__),
            True,
        )
    if layout == "legacy":
        return (
            "Installed (legacy /opt -> v{} available)".format(__version__),
            "Migrate /opt -> single-file v{} (recommended)".format(__version__),
            True,
        )
    if layout == "single-file":
        cmp_old, cmp_new = version_tuple(old_ver), version_tuple(__version__)
        if cmp_new > cmp_old:
            return (
                "Installed v{} (v{} available)".format(old_ver, __version__),
                "Update v{} -> v{} (recommended)".format(old_ver, __version__),
                True,
            )
        if cmp_new == cmp_old:
            return (
                "Installed & up to date (v{})".format(__version__),
                "Reinstall / Repair system command (v{})".format(__version__),
                False,
            )
        return (
            "Installed v{} (newer than this v{})".format(old_ver, __version__),
            "Install this v{} (downgrade)".format(__version__),
            False,
        )
    return (
        "Other file at /usr/local/bin/apt-repo-guard",
        "Replace with single-file v{}".format(__version__),
        False,
    )


def _needs_sudo_elevation(root_dir, needs_root, force_non_root=False):
    # type: (str, bool, bool) -> bool
    if not needs_root:
        return False
    if force_non_root:
        return True
    if not _is_live_linux_root(root_dir):
        return False
    return hasattr(os, "geteuid") and os.geteuid() != 0


def _run_menu_subcommand(
    sub_argv,
    needs_root,
    root_dir,
    con,
    input_fn=None,
    sudo_runner=None,
    force_non_root=False,
    bundle_path=None,
):
    # type: (List[str], bool, str, Console, Optional[Callable[[str], str]], Optional[Callable[[List[str]], int]], bool, Optional[str]) -> int
    """Run a menu subcommand in-process, or auto-elevate via sudo only when root is needed."""
    if _needs_sudo_elevation(root_dir, needs_root, force_non_root=force_non_root):
        entry = str(bundle_path or BUNDLE_PATH or os.path.realpath(sys.argv[0]))
        sudo_bin = shutil.which("sudo") if sudo_runner is None else "sudo"
        if not sudo_bin:
            con.error_box(
                "Administrator privileges required (sudo not found).",
                "This action modifies files under /etc or /usr/local.",
                "Run as root: python3 -B {} {}".format(entry, " ".join(sub_argv)),
            )
            return EXIT_PERMISSION
        cmd = [sudo_bin, sys.executable, "-B", entry] + sub_argv
        if sudo_runner is not None:
            return int(sudo_runner(cmd))
        try:
            return int(subprocess.run(cmd).returncode)
        except OSError as exc:
            con.error_box("Failed to run sudo.", str(exc), "sudo " + " ".join(cmd[1:]))
            return EXIT_ERROR
    return main(sub_argv, stdout=con.stdout, stderr=con.stderr, stdin=con.stdin, input_fn=input_fn)


def _run_interactive_menu(args, con, input_fn=None, sudo_runner=None, bundle_path=None):
    # type: (argparse.Namespace, Console, Optional[Callable[[str], str]], Optional[Callable[[List[str]], int]], Optional[str]) -> int
    extra = []  # type: List[str]
    if getattr(args, "no_color", False):
        extra.append("--no-color")
    elif getattr(args, "color", "auto") != "auto":
        extra.extend(["--color", args.color])
    if getattr(args, "quiet", False):
        extra.append("--quiet")
    if getattr(args, "verbose", False):
        extra.append("--verbose")

    active_bundle = bundle_path if bundle_path is not None else BUNDLE_PATH
    root_args = ["--root", args.root]
    if getattr(args, "backup_dir", None):
        root_args.extend(["--backup-dir", args.backup_dir])

    while True:
        profile = detect_system_profile(root_dir=args.root)
        bm = BackupManager(root_dir=args.root, backup_root=args.backup_dir)
        cli_status, install_label, recommend_install = _installed_cli_status(args.root)

        con.banner(
            "APT Repo Guard v{} — Interactive Terminal".format(__version__),
            "{} ({}) | CLI: {} | Baseline: {}".format(
                profile.pretty_name,
                profile.primary_arch or "?",
                cli_status,
                "SEALED" if bm.has_sealed_baseline() else "none yet",
            ),
        )
        con.write_out(
            "  Guide: Start with [1] Diagnose (safe, read-only) or [2] Apply Safe Repairs (backs up originals first)."
        )

        options = [
            ("1", "Diagnose system & test all APT mirrors live (read-only, no sudo needed)"),
            ("2", "Preview & Apply verified repo fixes + Ubuntu shutdown-update block"),
            ("3", "Check Ubuntu auto-update & shutdown-update status"),
            ("4", "List & restore original pre-install backup"),
            ("5", "Uninstall cleanly (restores original baseline)"),
        ]
        if active_bundle:
            options.append(("6", install_label))
            options.append(("7", "Print Bash tab-completion setup"))
            default_choice = "6" if recommend_install else "1"
        else:
            options.append(("6", "Print Bash tab-completion setup"))
            default_choice = "1"

        choice = con.menu_prompt(
            "Choose an action",
            options,
            default_choice=default_choice,
            input_fn=input_fn,
        )
        if choice == "q":
            return EXIT_OK

        if choice == "h" or choice.startswith("h:"):
            topic = choice[2:].strip() if choice.startswith("h:") else ""
            if topic:
                main(["help", topic] + extra, stdout=con.stdout, stderr=con.stderr, stdin=con.stdin)
            else:
                con.section("Help & Command Reference")
                build_parser().print_help(con.stdout)  # type: ignore
                con.write_out("\nMenu Keys:")
                con.write_out(
                    "  Enter = default action   1-{} = run action   h / ? (or 'h <cmd>') = help   0 / q = exit   Ctrl+C = cancel".format(
                        len(options)
                    )
                )
        elif choice == "1":
            _run_menu_subcommand(
                ["diagnose", "--check-apt-output"] + root_args + extra,
                needs_root=False,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif choice == "2":
            _run_menu_subcommand(
                ["apply"] + root_args + extra,
                needs_root=True,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif choice == "3":
            _run_menu_subcommand(
                ["autoupdate", "status"] + root_args + extra,
                needs_root=False,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif choice == "4":
            _run_menu_subcommand(
                ["restore"] + root_args + extra,
                needs_root=True,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif choice == "5":
            _run_menu_subcommand(
                ["uninstall"] + root_args + extra,
                needs_root=True,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif active_bundle and choice == "6":
            _run_menu_subcommand(
                ["install-cli", "--root", args.root] + extra,
                needs_root=True,
                root_dir=args.root,
                con=con,
                input_fn=input_fn,
                sudo_runner=sudo_runner,
                bundle_path=active_bundle,
            )
        elif (active_bundle and choice == "7") or (not active_bundle and choice == "6"):
            con.stdout.write(bash_completion_script())  # type: ignore

        if not con.pause(input_fn=input_fn):
            return EXIT_OK


KNOWN_COMMANDS = (
    "diagnose",
    "fix-repos",
    "apply",
    "autoupdate",
    "protect",
    "restore",
    "install-cli",
    "uninstall",
    "gui",
    "help",
    "completion",
)


def _check_unknown_command(argv, stderr_stream):
    # type: (List[str], object) -> Optional[int]
    """Git-style concise typo suggestion when the first positional command is unrecognized."""
    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok in ("--color", "--root", "--backup-dir"):
            i += 2
            continue
        if tok.startswith("-"):
            if tok in ("-h", "--help", "-V", "--version"):
                return None
            i += 1
            continue
        if tok in KNOWN_COMMANDS:
            return None
        matches = difflib.get_close_matches(tok, KNOWN_COMMANDS, n=3, cutoff=0.5)
        stderr_stream.write(  # type: ignore
            "apt-repo-guard: '{}' is not a command. See 'apt-repo-guard --help'.\n".format(tok)
        )
        if matches:
            stderr_stream.write("\nDid you mean:\n")  # type: ignore
            for m in matches:
                stderr_stream.write("  {}\n".format(m))  # type: ignore
        return EXIT_USAGE
    return None


def build_parser():
    # type: () -> argparse.ArgumentParser
    def _make_shared(suppress_defaults):
        # type: (bool) -> argparse.ArgumentParser
        p = argparse.ArgumentParser(add_help=False)
        d_col = argparse.SUPPRESS if suppress_defaults else "auto"
        d_bool = argparse.SUPPRESS if suppress_defaults else False
        p.add_argument("--color", choices=["auto", "always", "never"], default=d_col, help="ANSI color output (respects NO_COLOR).")
        p.add_argument("--no-color", action="store_true", default=d_bool, help="Disable ANSI colors (same as --color never / NO_COLOR=1).")
        p.add_argument("-q", "--quiet", action="store_true", default=d_bool, help="Suppress non-essential output.")
        p.add_argument("-v", "--verbose", action="store_true", default=d_bool, help="Show detailed step/probe logs.")
        p.add_argument("-y", "--yes", action="store_true", default=d_bool, help="Skip interactive confirmation prompts (for scripts/automation).")
        return p

    shared_root = _make_shared(suppress_defaults=False)
    shared_sub = _make_shared(suppress_defaults=True)

    epilog = (
        "Examples:\n"
        "  apt-repo-guard                               Interactive menu (auto-sudo when needed)\n"
        "  apt-repo-guard diagnose --check-apt-output   Read-only check\n"
        "  apt-repo-guard diagnose --json               Machine-readable JSON output\n"
        "  sudo apt-repo-guard apply -n                 Dry-run preview (no changes)\n"
        "  sudo apt-repo-guard apply -y                 Non-interactive apply (for scripts)\n"
        "  sudo apt-repo-guard restore                  Restore original pre-install baseline\n"
        "  apt-repo-guard help apply                    Show help for a specific command\n"
        "  apt-repo-guard gui [--lang en|ru|hy]         Open desktop GUI (default: English)\n\n"
        "Exit Codes:\n"
        "  0 = OK   1 = Error   2 = Usage   3 = Needs sudo   4 = Offline/Lock   130 = Ctrl+C\n"
    )
    parser = argparse.ArgumentParser(
        prog="apt-repo-guard",
        parents=[shared_root],
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description="Safe, live-probed EOL Linux APT mirror repair & Ubuntu shutdown-update guard.",
        epilog=epilog,
    )
    parser.add_argument("-V", "--version", action="version", version="apt-repo-guard {}".format(__version__))
    parser.add_argument("--root", default="/", help=argparse.SUPPRESS)
    parser.add_argument("--backup-dir", default=None, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command")

    def _add_root(p):
        p.add_argument("--root", default=argparse.SUPPRESS, help="System root directory (default: /).")
        p.add_argument("--backup-dir", default=argparse.SUPPRESS, help="Custom backup folder path.")

    p_diag = sub.add_parser("diagnose", parents=[shared_sub], help="Read-only inspection of OS, mirrors, locks, and shutdown updates.")
    _add_root(p_diag)
    p_diag.add_argument("--disable-dead-ppas", action="store_true", help="Preview disabling HTTP 404 third-party PPAs.")
    p_diag.add_argument("--check-apt-output", action="store_true", help="Also run & classify live `apt-get update` output.")
    p_diag.add_argument("--json", action="store_true", help="Emit machine-readable JSON on stdout.")
    p_diag.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_fix = sub.add_parser("fix-repos", parents=[shared_sub], help="Backup & repair only verified broken APT mirrors with auto-rollback.")
    _add_root(p_fix)
    p_fix.add_argument("-n", "--dry-run", action="store_true", help="Show exact diff without writing any file.")
    p_fix.add_argument("--disable-dead-ppas", action="store_true", help="Also comment out HTTP 404 third-party PPAs.")
    p_fix.add_argument("--skip-apt-verify", action="store_true", help="Skip post-apply `apt-get update` check.")
    p_fix.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_apply = sub.add_parser("apply", parents=[shared_sub], help="Full safe run: preview diff -> backup -> fix repos -> block Ubuntu shutdown updates -> verify.")
    _add_root(p_apply)
    p_apply.add_argument("-n", "--dry-run", action="store_true", help="Preview full plan without writing any file.")
    p_apply.add_argument("--disable-dead-ppas", action="store_true", help="Also comment out HTTP 404 third-party PPAs.")
    p_apply.add_argument("--autoupdate-all-distros", action="store_true", help="Also disable auto-updates on non-Ubuntu systems.")
    p_apply.add_argument("--skip-apt-verify", action="store_true", help="Skip post-apply `apt-get update` check.")
    p_apply.add_argument("--timeout", type=float, default=5.0, help="HTTP probe timeout in seconds (default: 5).")

    p_auto = sub.add_parser("autoupdate", parents=[shared_sub], help="Turn Ubuntu background & shutdown updates off, on, or check status.")
    p_auto.add_argument("mode", choices=["off", "on", "status"])
    _add_root(p_auto)
    p_auto.add_argument("--force", action="store_true", help="Allow applying on non-Ubuntu distros.")
    p_auto.add_argument("-n", "--dry-run", action="store_true", help="Preview without modifying files or timers.")
    p_auto.add_argument("--json", action="store_true", help="Emit JSON on stdout (for `status`).")

    p_prot = sub.add_parser("protect", parents=[shared_sub], help="Inspect browser versions or optionally freeze/unfreeze packages.")
    _add_root(p_prot)
    p_prot.add_argument("--hold", nargs="+", default=[], help="Optional package name(s) to freeze via apt-mark hold.")
    p_prot.add_argument("--unhold", nargs="+", default=[], help="Package name(s) to unfreeze via apt-mark unhold.")

    p_rest = sub.add_parser("restore", parents=[shared_sub], help="Restore original pre-install baseline (or a named step backup).")
    p_rest.add_argument("backup_id", nargs="?", default=None, help="Backup ID (omit to restore original baseline).")
    p_rest.add_argument("--list", action="store_true", help="List available backups.")
    p_rest.add_argument("--json", action="store_true", help="Emit JSON on stdout (for `--list`).")
    _add_root(p_rest)

    p_inst = sub.add_parser("install-cli", parents=[shared_sub], help="Install this single-file release as the `apt-repo-guard` system command.")
    p_inst.add_argument("-n", "--dry-run", action="store_true", help="Show what would be installed without writing anything.")
    p_inst.add_argument("--root", default=argparse.SUPPRESS, help=argparse.SUPPRESS)

    p_un = sub.add_parser("uninstall", parents=[shared_sub], help="Restore active baseline and remove the installed command, menu icon, and completion.")
    p_un.add_argument("--purge-backups", action="store_true", help="Also delete archived /var/backups/apt-repo-guard folder.")
    p_un.add_argument("-n", "--dry-run", action="store_true", help="Preview uninstall without removing anything.")
    _add_root(p_un)

    p_gui = sub.add_parser("gui", parents=[shared_sub], help="Open the trilingual desktop GUI (default: English; switchable to RU / HY).")
    p_gui.add_argument("--lang", choices=["en", "ru", "hy"], default=None, help="Initial UI language (default: en).")
    _add_root(p_gui)

    p_help = sub.add_parser("help", parents=[shared_sub], help="Show help for apt-repo-guard or a specific command.")
    p_help.add_argument("topic", nargs="?", default=None, help="Command name (e.g. diagnose, apply, restore).")

    p_comp = sub.add_parser("completion", parents=[shared_sub], help="Print shell tab-completion script (e.g. `completion bash`).")
    p_comp.add_argument("shell", choices=["bash"])

    return parser


def main(argv=None, stdout=None, stderr=None, stdin=None, input_fn=None):
    # type: (Optional[List[str]], Optional[object], Optional[object], Optional[object], Optional[Callable[[str], str]]) -> int
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    err_stream = stderr if stderr is not None else sys.stderr
    out_stream = stdout if stdout is not None else sys.stdout

    typo_rc = _check_unknown_command(raw_argv, err_stream)
    if typo_rc is not None:
        return typo_rc

    parser = build_parser()
    try:
        args = parser.parse_args(raw_argv)
        args._raw_argv = list(raw_argv)
        con = _make_console(args, stdout=out_stream, stderr=err_stream, stdin=stdin)
        if args.command == "help":
            if args.topic:
                if args.topic not in KNOWN_COMMANDS:
                    return _check_unknown_command([args.topic], err_stream) or EXIT_USAGE
                sub_actions = [a for a in parser._actions if isinstance(a, argparse._SubParsersAction)]
                if sub_actions and args.topic in sub_actions[0].choices:
                    sub_actions[0].choices[args.topic].print_help(con.stdout)  # type: ignore
                    return EXIT_OK
            parser.print_help(con.stdout)  # type: ignore
            return EXIT_OK
        if args.command == "gui":
            from .gui import launch_gui

            return launch_gui(lang=args.lang, root_dir=args.root)
        if args.command == "diagnose":
            return _cmd_diagnose(args, con)
        if args.command == "fix-repos":
            return _cmd_apply_or_fix(args, con, do_repos=True, do_autoupdate_off=False, input_fn=input_fn)
        if args.command == "apply":
            return _cmd_apply_or_fix(args, con, do_repos=True, do_autoupdate_off=True, input_fn=input_fn)
        if args.command == "autoupdate":
            return _cmd_autoupdate(args, con)
        if args.command == "protect":
            return _cmd_protect(args, con)
        if args.command == "restore":
            return _cmd_restore(args, con, input_fn=input_fn)
        if args.command == "uninstall":
            return _cmd_uninstall(args, con, input_fn=input_fn)
        if args.command == "completion":
            con.stdout.write(bash_completion_script())  # type: ignore
            return EXIT_OK
        if args.command == "install-cli":
            return _cmd_install_cli(args, con, input_fn=input_fn)
        if con.interactive or input_fn is not None:
            return _run_interactive_menu(args, con, input_fn=input_fn)
        parser.print_help(con.stdout)  # type: ignore
        return EXIT_OK
    except KeyboardInterrupt:
        err_stream.write("\nCancelled by user (Ctrl+C). No partial writes left behind.\n")  # type: ignore
        return EXIT_INTERRUPTED
    except BrokenPipeError:
        return EXIT_OK

"""Safe APT sources.list parser, conservative repair planner, and apt-get update error classifier."""

import os
import re
from typing import Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from .distro import SystemProfile
from .probe import ProbeResult, probe_apt_repo

UBUNTU_ACTIVE_HOST_RE = re.compile(
    r"^(?:[a-z]{2}\.)?(?:archive|security|ports)\.ubuntu\.com$", re.IGNORECASE
)
DEBIAN_ACTIVE_HOST_RE = re.compile(
    r"^(?:deb|ftp(?:\.[a-z]{2})?|security)\.debian\.org$", re.IGNORECASE
)


class SourceEntry(object):
    """Represents one active `deb` or `deb-src` line inside sources.list or sources.list.d/*.list."""

    def __init__(
        self,
        file_path,
        line_no,
        raw_line,
        entry_type,
        options_raw,
        uri,
        suite,
        components,
        inline_comment="",
    ):
        # type: (str, int, str, str, str, str, str, List[str], str) -> None
        self.file_path = file_path
        self.line_no = line_no
        self.raw_line = raw_line
        self.entry_type = entry_type
        self.options_raw = options_raw
        self.uri = uri
        self.suite = suite
        self.components = list(components)
        self.inline_comment = inline_comment
        self.category = classify_repo_category(uri, components)

    @property
    def host(self):
        # type: () -> str
        return (urlparse(self.uri).hostname or "").lower()

    def has_arch_option(self):
        # type: () -> bool
        return bool(re.search(r"\barch\s*=", self.options_raw))

    def format_line(self, new_uri=None, pin_arch=None):
        # type: (Optional[str], Optional[str]) -> str
        uri_str = new_uri if new_uri is not None else self.uri
        opts = self.options_raw.strip()
        if pin_arch and not self.has_arch_option():
            if opts.startswith("[") and opts.endswith("]"):
                inner = opts[1:-1].strip()
                opts = "[{} arch={}]".format(inner, pin_arch) if inner else "[arch={}]".format(pin_arch)
            else:
                opts = "[arch={}]".format(pin_arch)
        parts = [self.entry_type]
        if opts:
            parts.append(opts)
        parts.append(uri_str)
        parts.append(self.suite)
        parts.extend(self.components)
        line = " ".join(parts)
        if self.inline_comment:
            line += " " + self.inline_comment
        return line


class RepoAction(object):
    """One proposed or applied conservative action for a single APT source entry."""

    def __init__(self, entry, action, new_line, reason, old_probe, new_probe=None):
        # type: (SourceEntry, str, str, str, ProbeResult, Optional[ProbeResult]) -> None
        self.entry = entry
        self.action = action  # "keep" | "rewrite_url" | "disable_line" | "pin_arch" | "warn_only"
        self.new_line = new_line
        self.reason = reason
        self.old_probe = old_probe
        self.new_probe = new_probe


class RepairPlan(object):
    """Complete conservative repair plan for a Linux machine."""

    def __init__(self):
        # type: () -> None
        self.actions = []  # type: List[RepoAction]
        self.offline_detected = False
        self.remove_foreign_archs = []  # type: List[str]
        self.pin_arch_fallback = None  # type: Optional[str]
        self.needs_ignore_valid_until = False
        self.needs_force_ipv4 = False
        self.warnings = []  # type: List[str]

    @property
    def has_source_edits(self):
        # type: () -> bool
        return any(a.action in ("rewrite_url", "disable_line", "pin_arch") for a in self.actions)


def classify_repo_category(uri, components):
    # type: (str, List[str]) -> str
    parsed = urlparse(uri)
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if host == "archive.canonical.com" and ("partner" in components or "/ubuntu" in path):
        return "canonical_partner"
    if host == "old-releases.ubuntu.com" or UBUNTU_ACTIVE_HOST_RE.match(host):
        return "official_ubuntu"
    if host in ("raspbian.raspberrypi.org", "legacy.raspbian.org", "mirrordirector.raspbian.org"):
        return "official_raspbian"
    if host == "archive.raspberrypi.org":
        return "rpi_foundation"
    if host == "archive.debian.org" or DEBIAN_ACTIVE_HOST_RE.match(host):
        return "official_debian"
    return "third_party"


def parse_sources_line(file_path, line_no, raw_line):
    # type: (str, int, str) -> Optional[SourceEntry]
    stripped = raw_line.strip()
    if not stripped or stripped.startswith("#"):
        return None
    inline_comment = ""
    code_part = stripped
    if " #" in code_part:
        idx = code_part.index(" #")
        inline_comment = code_part[idx + 1 :].strip()
        code_part = code_part[:idx].strip()

    m = re.match(r"^(deb(?:-src)?)\s+(?:(\[[^\]]+\])\s+)?(\S+)\s+(\S+)(?:\s+(.*))?$", code_part)
    if not m:
        return None
    entry_type = m.group(1)
    options_raw = (m.group(2) or "").strip()
    uri = m.group(3).strip()
    suite = m.group(4).strip()
    comp_str = (m.group(5) or "").strip()
    components = [c for c in comp_str.split() if c]
    if not uri.startswith(("http://", "https://")):
        return None
    return SourceEntry(
        file_path=file_path,
        line_no=line_no,
        raw_line=raw_line.rstrip("\n"),
        entry_type=entry_type,
        options_raw=options_raw,
        uri=uri,
        suite=suite,
        components=components,
        inline_comment=inline_comment,
    )


def list_apt_source_files(root_dir="/"):
    # type: (str) -> List[str]
    files = []  # type: List[str]
    main_list = os.path.join(root_dir, "etc", "apt", "sources.list")
    if os.path.isfile(main_list):
        files.append(main_list)
    list_dir = os.path.join(root_dir, "etc", "apt", "sources.list.d")
    if os.path.isdir(list_dir):
        for name in sorted(os.listdir(list_dir)):
            if name.endswith(".list"):
                full = os.path.join(list_dir, name)
                if os.path.isfile(full):
                    files.append(full)
    return files


def parse_sources_files(root_dir="/"):
    # type: (str) -> List[SourceEntry]
    entries = []  # type: List[SourceEntry]
    for path in list_apt_source_files(root_dir=root_dir):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for idx, line in enumerate(fh, 1):
                entry = parse_sources_line(path, idx, line)
                if entry is not None:
                    entries.append(entry)
    return entries


def _candidate_archive_uri(entry, candidate_map=None):
    # type: (SourceEntry, Optional[Dict[str, str]]) -> Optional[str]
    if candidate_map and entry.uri in candidate_map:
        return candidate_map[entry.uri]
    if candidate_map and entry.uri.rstrip("/") in candidate_map:
        return candidate_map[entry.uri.rstrip("/")]

    parsed = urlparse(entry.uri)
    host = (parsed.hostname or "").lower()
    if entry.category == "official_raspbian" and host != "legacy.raspbian.org":
        return "http://legacy.raspbian.org/raspbian/"
    if entry.category == "official_ubuntu" and host != "old-releases.ubuntu.com":
        return "http://old-releases.ubuntu.com/ubuntu/"
    if entry.category == "official_debian" and host != "archive.debian.org":
        if host == "security.debian.org":
            return "http://archive.debian.org/debian-security/"
        return "http://archive.debian.org/debian/"
    return None


def _release_matches(probe, requested_suite, primary_arch):
    # type: (ProbeResult, str, str) -> bool
    if probe.status != "http_200":
        return False
    base_suite = requested_suite.lower().split("-", 1)[0].split("/", 1)[0]
    # Verify suite/codename matches if present in Release metadata
    if probe.codename or probe.release_suite:
        ok_name = (
            probe.codename == base_suite
            or probe.codename == requested_suite.lower()
            or probe.release_suite == requested_suite.lower()
            or probe.release_suite.startswith(base_suite)
        )
        if not ok_name:
            return False
    # Verify host primary architecture is actually served by that archive mirror
    if primary_arch and probe.architectures:
        if primary_arch.lower() not in [a.lower() for a in probe.architectures]:
            return False
    return True


def plan_repo_repairs(
    entries,
    profile,
    probe_fn=probe_apt_repo,
    disable_dead_ppas=False,
    candidate_map=None,
    timeout=5.0,
    on_probe_progress=None,
):
    # type: (List[SourceEntry], SystemProfile, Callable[..., ProbeResult], bool, Optional[Dict[str, str]], float, Optional[Callable[[int, int, str], None]]) -> RepairPlan
    """Live-probe every configured APT repo and build a strictly safe, conservative repair plan."""
    plan = RepairPlan()
    ipv4_only = not profile.has_ipv6_default_route
    plan.needs_force_ipv4 = ipv4_only

    if profile.clock_looks_wrong:
        plan.warnings.append(
            "System clock year is {} (< 2024). Wrong clocks on RTC-less Raspberry Pis break HTTPS repos! Sync time first.".format(
                profile.clock_year
            )
        )

    # Check bogus `armv7l` foreign architecture on `armhf` Raspberry Pi
    if profile.primary_arch == "armhf" and "armv7l" in profile.foreign_archs:
        used_count = profile.foreign_arch_package_counts.get("armv7l", 0)
        if used_count == 0:
            plan.remove_foreign_archs.append("armv7l")
        else:
            plan.pin_arch_fallback = "armhf"
            plan.warnings.append(
                "Foreign arch 'armv7l' is referenced by {} installed package(s); keeping dpkg arch and pinning [arch=armhf] on repos instead.".format(
                    used_count
                )
            )

    # Probe all unique (uri, suite) pairs once (cached) with live progress callback
    unique_pairs = []  # type: List[Tuple[str, str]]
    for entry in entries:
        key = (entry.uri, entry.suite)
        if key not in unique_pairs:
            unique_pairs.append(key)

    probe_cache = {}  # type: Dict[Tuple[str, str], ProbeResult]
    total_pairs = len(unique_pairs)
    for idx, key in enumerate(unique_pairs, 1):
        uri, suite = key
        if on_probe_progress is not None:
            on_probe_progress(idx, total_pairs, "Probing {} ({})...".format(uri, suite))
        probe_cache[key] = probe_fn(uri, suite, timeout=timeout, ipv4_only=ipv4_only)

    # Offline safety check: if NO repo got ANY HTTP status back, machine has no internet!
    any_http_reply = any(
        res.status in ("http_200", "http_404", "http_other") for res in probe_cache.values()
    )
    any_primary_ok = any(
        probe_cache[(e.uri, e.suite)].status == "http_200"
        and e.category in ("official_ubuntu", "official_raspbian", "official_debian", "rpi_foundation")
        for e in entries
    )

    if entries and not any_http_reply:
        plan.offline_detected = True
        plan.warnings.append(
            "No repositories answered over HTTP/HTTPS (offline or DNS unreachable). Refusing to modify any repository links while offline!"
        )
        for entry in entries:
            res = probe_cache[(entry.uri, entry.suite)]
            plan.actions.append(
                RepoAction(
                    entry=entry,
                    action="keep",
                    new_line=entry.raw_line,
                    reason="Offline — kept untouched for safety ({})".format(res.error),
                    old_probe=res,
                )
            )
        return plan

    for entry in entries:
        old_res = probe_cache[(entry.uri, entry.suite)]
        pin_arch = plan.pin_arch_fallback if (plan.pin_arch_fallback and not entry.has_arch_option()) else None

        # 1. Working HTTP 200 mirror -> NEVER rewrite URL!
        if old_res.status == "http_200":
            if "archive.debian.org" in entry.uri:
                plan.needs_ignore_valid_until = True
            if pin_arch:
                plan.actions.append(
                    RepoAction(
                        entry=entry,
                        action="pin_arch",
                        new_line=entry.format_line(pin_arch=pin_arch),
                        reason="Active HTTP 200; pinned [arch={}] to silence armv7l warnings safely".format(pin_arch),
                        old_probe=old_res,
                    )
                )
            else:
                plan.actions.append(
                    RepoAction(
                        entry=entry,
                        action="keep",
                        new_line=entry.raw_line,
                        reason="Healthy HTTP 200 ({}) — untouched".format(old_res.codename or entry.suite),
                        old_probe=old_res,
                    )
                )
            continue

        # 2. Retired Canonical Partner repo (`archive.canonical.com`) -> disable ONLY if internet & primary mirror verified OK
        if entry.category == "canonical_partner":
            if any_primary_ok:
                commented = "# [apt-repo-guard: disabled retired unreachable Canonical Partner repo] " + entry.raw_line
                plan.actions.append(
                    RepoAction(
                        entry=entry,
                        action="disable_line",
                        new_line=commented,
                        reason="Retired Canonical Partner repo unreachable ({}) while primary Ubuntu mirror is healthy".format(
                            old_res.error or old_res.status
                        ),
                        old_probe=old_res,
                    )
                )
            else:
                plan.actions.append(
                    RepoAction(
                        entry=entry,
                        action="warn_only",
                        new_line=entry.raw_line,
                        reason="Canonical Partner unreachable, but primary mirror not confirmed 200 — kept untouched for safety",
                        old_probe=old_res,
                    )
                )
            continue

        # 3. Official OS mirror returning HTTP 404/410 -> probe verified archive/legacy target!
        if entry.category in ("official_raspbian", "official_ubuntu", "official_debian") and old_res.status == "http_404":
            cand_uri = _candidate_archive_uri(entry, candidate_map=candidate_map)
            if cand_uri:
                cand_key = (cand_uri, entry.suite)
                if cand_key not in probe_cache:
                    probe_cache[cand_key] = probe_fn(cand_uri, entry.suite, timeout=timeout, ipv4_only=ipv4_only)
                new_res = probe_cache[cand_key]
                if _release_matches(new_res, entry.suite, profile.primary_arch):
                    if "archive.debian.org" in cand_uri:
                        plan.needs_ignore_valid_until = True
                    plan.actions.append(
                        RepoAction(
                            entry=entry,
                            action="rewrite_url",
                            new_line=entry.format_line(new_uri=cand_uri, pin_arch=pin_arch),
                            reason="Old mirror returned HTTP 404; verified archive mirror HTTP 200 ({})".format(cand_uri),
                            old_probe=old_res,
                            new_probe=new_res,
                        )
                    )
                    continue
                plan.warnings.append(
                    "Refused to rewrite {}:{} -> {} because archive probe failed or mismatched ({}).".format(
                        entry.file_path, entry.line_no, cand_uri, new_res.error or new_res.status
                    )
                )
                plan.actions.append(
                    RepoAction(
                        entry=entry,
                        action="warn_only",
                        new_line=entry.raw_line,
                        reason="Old mirror 404, but candidate archive {} did not validate HTTP 200 — left untouched".format(
                            cand_uri
                        ),
                        old_probe=old_res,
                        new_probe=new_res,
                    )
                )
                continue

        # 4. Third-party PPAs / external repos -> never disable silently unless explicitly requested!
        if entry.category == "third_party" and old_res.status == "http_404" and disable_dead_ppas and any_primary_ok:
            commented = "# [apt-repo-guard: disabled HTTP 404 third-party repo] " + entry.raw_line
            plan.actions.append(
                RepoAction(
                    entry=entry,
                    action="disable_line",
                    new_line=commented,
                    reason="Third-party repo returned HTTP 404 (--disable-dead-ppas enabled)",
                    old_probe=old_res,
                )
            )
            continue

        plan.warnings.append(
            "Repo {}:{} ({} {}) failed probe ({}) — left untouched for safety.".format(
                entry.file_path, entry.line_no, entry.uri, entry.suite, old_res.error or old_res.status
            )
        )
        plan.actions.append(
            RepoAction(
                entry=entry,
                action="warn_only",
                new_line=entry.raw_line,
                reason="Unhealthy ({}) — reported only, not modified".format(old_res.error or old_res.status),
                old_probe=old_res,
            )
        )

    return plan


def apply_source_plan(plan):
    # type: (RepairPlan) -> List[str]
    """Atomically apply planned line replacements to each modified APT sources file."""
    edits_by_file = {}  # type: Dict[str, Dict[int, str]]
    for act in plan.actions:
        if act.action in ("rewrite_url", "disable_line", "pin_arch"):
            edits_by_file.setdefault(act.entry.file_path, {})[act.entry.line_no] = act.new_line

    modified_files = []  # type: List[str]
    for path, line_map in sorted(edits_by_file.items()):
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            orig_lines = fh.readlines()
        new_lines = []  # type: List[str]
        for idx, line in enumerate(orig_lines, 1):
            if idx in line_map:
                new_lines.append(line_map[idx].rstrip("\r\n") + "\n")
            else:
                new_lines.append(line.rstrip("\r\n") + "\n")
        tmp_path = path + ".apt-repo-guard-tmp"
        with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
            fh.writelines(new_lines)
        os.replace(tmp_path, path)
        modified_files.append(path)
    return modified_files


def build_apt_tuning_text(plan):
    # type: (RepairPlan) -> str
    lines = [
        "// Managed by apt-repo-guard — safe APT timeouts and network defaults",
        'Acquire::http::Timeout "10";',
        'Acquire::https::Timeout "10";',
        'Acquire::Retries "1";',
    ]
    if plan.needs_force_ipv4:
        lines.append('Acquire::ForceIPv4 "true";')
    if plan.needs_ignore_valid_until:
        lines.append('Acquire::Check-Valid-Until "false";')
    return "\n".join(lines) + "\n"


def apt_tuning_needs_changes(plan, root_dir="/"):
    # type: (RepairPlan, str) -> bool
    conf_path = os.path.join(root_dir, "etc", "apt", "apt.conf.d", "99-apt-repo-guard-tuning")
    expected = build_apt_tuning_text(plan)
    if not os.path.isfile(conf_path):
        return True
    with open(conf_path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read().replace("\r\n", "\n") != expected


def write_apt_tuning_config(plan, root_dir="/"):
    # type: (RepairPlan, str) -> str
    """Write conservative APT timeout / IPv4 / Valid-Until drop-in config."""
    conf_dir = os.path.join(root_dir, "etc", "apt", "apt.conf.d")
    os.makedirs(conf_dir, exist_ok=True)
    conf_path = os.path.join(conf_dir, "99-apt-repo-guard-tuning")
    tmp_path = conf_path + ".apt-repo-guard-tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(build_apt_tuning_text(plan))
    os.replace(tmp_path, conf_path)
    return conf_path


def classify_apt_update_output(output_text):
    # type: (str) -> List[Dict[str, str]]
    """Translate cryptic apt-get update errors/warnings into clear human-readable causes."""
    findings = []  # type: List[Dict[str, str]]
    seen = set()

    def _add(code, severity, summary, hint):
        # type: (str, str, str, str) -> None
        if code not in seen:
            seen.add(code)
            findings.append(
                {"code": code, "severity": severity, "summary": summary, "hint": hint}
            )

    if "archive.canonical.com" in output_text and (
        "Failed to fetch" in output_text or "Err:" in output_text or "timed out" in output_text
    ):
        _add(
            "canonical_partner_dead",
            "warning",
            "Retired Canonical Partner repository (archive.canonical.com) is unreachable/timing out.",
            "Run `sudo ./apt-repo-guard apply` to comment out this obsolete partner line safely.",
        )

    if "doesn't support architecture 'armv7l'" in output_text:
        _add(
            "bogus_armv7l_arch",
            "notice",
            "APT is looking for bogus foreign architecture 'armv7l' (32-bit Raspbian uses 'armhf').",
            "Run `sudo ./apt-repo-guard apply` to safely remove unused 'armv7l' (or pin [arch=armhf]).",
        )

    if "NO_PUBKEY" in output_text or "EXPKEYSIG" in output_text or "signatures were invalid" in output_text:
        key_match = re.search(r"(?:NO_PUBKEY|EXPKEYSIG)\s+([0-9A-Fa-f]+)", output_text)
        key_id = key_match.group(1) if key_match else "unknown"
        _add(
            "gpg_key_issue",
            "error",
            "A repository signing key is missing or expired (key: {}).".format(key_id),
            "This comes from an older third-party PPA/repo (such as nodesource). Inspect `/etc/apt/sources.list.d/` before editing or disabling that specific third-party repo.",
        )

    if "is not valid yet" in output_text:
        _add(
            "clock_skew",
            "error",
            "APT rejected a Release file because the computer's system clock is behind the real date.",
            "Sync the Raspberry Pi clock first (e.g. `https-time-sync` or `sudo date -s ...`), then re-run.",
        )

    if "changed its 'Suite' value" in output_text or "changed its 'Origin' value" in output_text:
        _add(
            "releaseinfo_change",
            "error",
            "An archived OS repository changed its Suite label (e.g., stable -> oldoldstable).",
            "Safe to refresh with `sudo apt-get update --allow-releaseinfo-change` (handled automatically by apt-repo-guard).",
        )

    if "404  Not Found" in output_text or "does not have a Release file" in output_text:
        _add(
            "repo_404",
            "error",
            "One or more configured repositories returned HTTP 404 Not Found.",
            "Run `sudo ./apt-repo-guard diagnose` to see the exact failing file and verified archive replacement.",
        )

    if "Could not get lock" in output_text or "Unable to acquire the dpkg frontend lock" in output_text:
        _add(
            "dpkg_lock",
            "error",
            "Another background updater (such as unattended-upgrades) is holding the dpkg lock.",
            "Wait for it to finish, then run `sudo ./apt-repo-guard autoupdate off` so it stops interrupting active sessions.",
        )

    return findings

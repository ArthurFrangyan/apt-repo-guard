"""Zero-dependency Terminal UI/UX helpers (Python 3.6+ stdlib, NO_COLOR & LC_ALL=C safe)."""

import os
import sys
from typing import Callable, List, Optional, Tuple

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2
EXIT_PERMISSION = 3
EXIT_PREFLIGHT = 4
EXIT_INTERRUPTED = 130


def _stream_supports_utf8(stream):
    # type: (object) -> bool
    enc = getattr(stream, "encoding", None) or ""
    return "utf" in enc.lower()


def _stream_is_tty(stream):
    # type: (object) -> bool
    fn = getattr(stream, "isatty", None)
    if callable(fn):
        try:
            return bool(fn())
        except Exception:
            return False
    return False


class Console(object):
    """Best-practice POSIX/clig.dev terminal renderer: color-aware, UTF-8/ASCII adaptive, stdout/stderr clean."""

    ANSI_RESET = "\x1b[0m"
    ANSI_BOLD = "\x1b[1m"
    ANSI_DIM = "\x1b[2m"
    ANSI_RED = "\x1b[31m"
    ANSI_GREEN = "\x1b[32m"
    ANSI_YELLOW = "\x1b[33m"
    ANSI_BLUE = "\x1b[34m"
    ANSI_CYAN = "\x1b[36m"

    def __init__(
        self,
        color_mode="auto",
        quiet=False,
        verbose=False,
        stdout=None,
        stderr=None,
        stdin=None,
    ):
        # type: (str, bool, bool, Optional[object], Optional[object], Optional[object]) -> None
        self.stdout = stdout if stdout is not None else sys.stdout
        self.stderr = stderr if stderr is not None else sys.stderr
        self.stdin = stdin if stdin is not None else sys.stdin
        self.quiet = bool(quiet)
        self.verbose = bool(verbose)
        self.color_mode = color_mode
        self.use_color = self._resolve_color(color_mode)
        self.use_utf8 = _stream_supports_utf8(self.stdout)
        self.interactive = _stream_is_tty(self.stdin) and _stream_is_tty(self.stdout)

    def _resolve_color(self, mode):
        # type: (str) -> bool
        if mode == "never":
            return False
        if mode == "always":
            return True
        if os.environ.get("NO_COLOR") is not None and os.environ.get("NO_COLOR") != "":
            return False
        if "NO_COLOR" in os.environ and os.environ.get("NO_COLOR") == "":
            # Standard allows empty NO_COLOR to mean unset; non-empty disables color
            pass
        if os.environ.get("TERM", "").lower() == "dumb":
            return False
        if os.environ.get("FORCE_COLOR") not in (None, "", "0"):
            return True
        return _stream_is_tty(self.stdout)

    def style(self, text, *codes):
        # type: (str, *str) -> str
        if not self.use_color or not codes:
            return text
        return "".join(codes) + text + self.ANSI_RESET

    @property
    def sym_ok(self):
        # type: () -> str
        return "\u2713" if self.use_utf8 else "+"

    @property
    def sym_warn(self):
        # type: () -> str
        return "\u26a0" if self.use_utf8 else "!"

    @property
    def sym_fail(self):
        # type: () -> str
        return "\u2717" if self.use_utf8 else "x"

    @property
    def sym_arrow(self):
        # type: () -> str
        return "\u2192" if self.use_utf8 else "->"

    @property
    def rule_char(self):
        # type: () -> str
        return "\u2500" if self.use_utf8 else "-"

    def write_out(self, text=""):
        # type: (str) -> None
        if self.quiet:
            return
        self.stdout.write(text + "\n")  # type: ignore
        self.stdout.flush()  # type: ignore

    def write_err(self, text=""):
        # type: (str) -> None
        self.stderr.write(text + "\n")  # type: ignore
        self.stderr.flush()  # type: ignore

    def badge(self, level, label=None):
        # type: (str, Optional[str]) -> str
        lv = level.upper()
        text = label or lv
        if lv in ("OK", "KEEP", "PASS", "DONE"):
            return self.style("[{} {}]".format(self.sym_ok, text), self.ANSI_GREEN, self.ANSI_BOLD)
        if lv in ("WARN", "WARN_ONLY", "NOTICE", "SKIP"):
            return self.style("[{} {}]".format(self.sym_warn, text), self.ANSI_YELLOW, self.ANSI_BOLD)
        if lv in ("FAIL", "ERROR", "ERR", "DISABLE_LINE"):
            return self.style("[{} {}]".format(self.sym_fail, text), self.ANSI_RED, self.ANSI_BOLD)
        if lv in ("REWRITE_URL", "PIN_ARCH", "CHANGE"):
            return self.style("[{} {}]".format(self.sym_arrow, text), self.ANSI_CYAN, self.ANSI_BOLD)
        return self.style("[{}]".format(text), self.ANSI_BLUE, self.ANSI_BOLD)

    def banner(self, title, subtitle=""):
        # type: (str, str) -> None
        if self.quiet:
            return
        width = max(len(title), len(subtitle), 44)
        line = self.rule_char * min(width + 4, 76)
        self.write_out(self.style(line, self.ANSI_CYAN))
        self.write_out("  " + self.style(title, self.ANSI_BOLD, self.ANSI_CYAN))
        if subtitle:
            self.write_out("  " + self.style(subtitle, self.ANSI_DIM))
        self.write_out(self.style(line, self.ANSI_CYAN))

    def section(self, heading):
        # type: (str) -> None
        if self.quiet:
            return
        self.write_out("")
        self.write_out(self.style(heading, self.ANSI_BOLD))
        self.write_out(self.style(self.rule_char * min(len(heading), 60), self.ANSI_DIM))

    def kv_table(self, rows):
        # type: (List[Tuple[str, str]]) -> None
        if self.quiet or not rows:
            return
        pad = max(len(k) for k, _ in rows)
        for key, val in rows:
            k_styled = self.style(key.ljust(pad), self.ANSI_DIM)
            self.write_out("  {} : {}".format(k_styled, val))

    def diff_box(self, title, changes):
        # type: (str, List[Tuple[str, str, str]]) -> None
        """Display clear Before -> After changes as (location, old_line, new_line)."""
        if self.quiet or not changes:
            return
        self.section(title)
        for loc, old_line, new_line in changes:
            self.write_out("  " + self.style(loc, self.ANSI_BOLD))
            if old_line:
                self.write_out("    " + self.style("- " + old_line, self.ANSI_RED))
            if new_line:
                self.write_out("    " + self.style("+ " + new_line, self.ANSI_GREEN))

    def step_progress(self, current, total, message):
        # type: (int, int, str) -> None
        """Render non-freezing progress on stderr (single-line overwrite on TTY, plain lines otherwise)."""
        if self.quiet:
            return
        prefix = "[{}/{}]".format(current, total)
        if _stream_is_tty(self.stderr) and self.use_color:
            self.stderr.write("\r\x1b[K{} {}".format(self.style(prefix, self.ANSI_CYAN), message))  # type: ignore
            self.stderr.flush()  # type: ignore
        elif self.verbose:
            self.write_err("{} {}".format(prefix, message))

    def clear_progress(self):
        # type: () -> None
        if _stream_is_tty(self.stderr) and self.use_color and not self.quiet:
            self.stderr.write("\r\x1b[K")  # type: ignore
            self.stderr.flush()  # type: ignore

    def error_box(self, problem, why="", fix=""):
        # type: (str, str, str) -> None
        """Actionable error card: Problem + Why + Exact copy-pasteable Fix command."""
        self.clear_progress()
        self.write_err("")
        self.write_err("{} {}".format(self.badge("FAIL", "ERROR"), self.style(problem, self.ANSI_BOLD)))
        if why:
            self.write_err("  {} {}".format(self.style("Why:", self.ANSI_YELLOW), why))
        if fix:
            self.write_err("  {} {}".format(self.style("Fix:", self.ANSI_GREEN), self.style(fix, self.ANSI_BOLD)))

    def confirm(self, prompt, default_yes=True, assume_yes=False, input_fn=None):
        # type: (str, bool, bool, Optional[Callable[[str], str]]) -> bool
        """Safe confirmation prompt: skips when --yes or non-interactive, asks [Y/n] on TTY."""
        if assume_yes:
            return True
        if input_fn is None and not self.interactive:
            return True
        hint = "[Y/n]" if default_yes else "[y/N]"
        reader = input_fn if input_fn is not None else input
        while True:
            ans = reader("{} {} ".format(prompt, hint)).strip().lower()
            if not ans:
                return default_yes
            if ans in ("y", "yes"):
                return True
            if ans in ("n", "no"):
                return False
            self.write_err("Please enter 'y' or 'n'.")

    def menu_prompt(self, title, options, default_choice=None, input_fn=None, show_help=True):
        # type: (str, List[Tuple[str, str]], Optional[str], Optional[Callable[[str], str]], bool) -> str
        """Render a clean numbered interactive menu with optional smart default and return key (or 'h'/'q')."""
        self.section(title)
        key_width = max([len("[{}]".format(k)) for k, _ in options] + [5])
        for key, desc in options:
            lbl = "[{}]".format(key).ljust(key_width)
            self.write_out("  {}  {}".format(self.style(lbl, self.ANSI_CYAN, self.ANSI_BOLD), desc))
        if show_help:
            self.write_out(
                "  {}  Help (CLI commands, flags & examples)".format(
                    self.style("[h/?]".ljust(key_width), self.ANSI_DIM)
                )
            )
        self.write_out("  {}  Exit".format(self.style("[0/q]".ljust(key_width), self.ANSI_DIM)))
        reader = input_fn if input_fn is not None else input
        valid = set(k.lower() for k, _ in options)
        exit_keys = set(["0", "q", "quit", "exit"])
        help_keys = set(["h", "?", "help", "-h", "--help"])
        default_norm = default_choice.lower() if default_choice else None
        prompt_text = "\nChoose an option [{}]: ".format(default_choice) if default_choice else "\nChoose an option: "
        while True:
            try:
                choice = reader(prompt_text).strip().lower()
            except (EOFError, StopIteration):
                return "q"
            if not choice and default_norm and default_norm in valid:
                return default_norm
            if choice in exit_keys:
                return "q"
            if show_help:
                if choice in help_keys:
                    return "h"
                parts = choice.split(None, 1)
                if len(parts) == 2 and parts[0] in ("h", "?", "help"):
                    return "h:" + parts[1].strip()
            if choice in valid:
                return choice
            extra_hint = "h/? (help), 0/q (exit)" if show_help else "0/q (exit)"
            self.write_err("Invalid choice '{}'. Enter one of: {}, {}".format(choice, ", ".join(sorted(valid)), extra_hint))

    def pause(self, message="Press Enter to return to the menu...", input_fn=None):
        # type: (str, Optional[Callable[[str], str]]) -> bool
        """Pause after a menu action before redrawing the loop; returns False on EOF."""
        reader = input_fn if input_fn is not None else input
        try:
            reader("\n" + self.style(message, self.ANSI_DIM) + " ")
            return True
        except (EOFError, StopIteration):
            return False


def bash_completion_script():
    # type: () -> str
    return """# Bash completion for apt-repo-guard
_apt_repo_guard_completions() {
    local cur prev words cword
    cur="${COMP_WORDS[COMP_CWORD]}"
    prev="${COMP_WORDS[COMP_CWORD-1]}"

    local cmds="diagnose apply fix-repos autoupdate protect restore uninstall install-cli gui help completion"
    local global_opts="--help --version --color --no-color --quiet --verbose --yes"

    if [ "$COMP_CWORD" -eq 1 ]; then
        COMPREPLY=( $(compgen -W "$cmds $global_opts" -- "$cur") )
        return 0
    fi

    case "${COMP_WORDS[1]}" in
        diagnose)
            COMPREPLY=( $(compgen -W "--check-apt-output --disable-dead-ppas --json --timeout --root --backup-dir $global_opts" -- "$cur") )
            ;;
        apply)
            COMPREPLY=( $(compgen -W "--dry-run --yes --disable-dead-ppas --autoupdate-all-distros --skip-apt-verify --timeout --root --backup-dir $global_opts" -- "$cur") )
            ;;
        fix-repos)
            COMPREPLY=( $(compgen -W "--dry-run --yes --disable-dead-ppas --skip-apt-verify --timeout --root --backup-dir $global_opts" -- "$cur") )
            ;;
        autoupdate)
            if [ "$COMP_CWORD" -eq 2 ]; then
                COMPREPLY=( $(compgen -W "status off on" -- "$cur") )
            else
                COMPREPLY=( $(compgen -W "--force --dry-run --yes --json --root --backup-dir $global_opts" -- "$cur") )
            fi
            ;;
        protect)
            COMPREPLY=( $(compgen -W "--hold --unhold --root --backup-dir $global_opts" -- "$cur") )
            ;;
        restore)
            COMPREPLY=( $(compgen -W "--list --json --yes --root --backup-dir $global_opts" -- "$cur") )
            ;;
        uninstall)
            COMPREPLY=( $(compgen -W "--purge-backups --dry-run --yes --root --backup-dir $global_opts" -- "$cur") )
            ;;
        install-cli)
            COMPREPLY=( $(compgen -W "-n --dry-run -y --yes $global_opts" -- "$cur") )
            ;;
        gui)
            COMPREPLY=( $(compgen -W "--lang en ru hy $global_opts" -- "$cur") )
            ;;
        help)
            COMPREPLY=( $(compgen -W "$cmds" -- "$cur") )
            ;;
        completion)
            COMPREPLY=( $(compgen -W "bash" -- "$cur") )
            ;;
    esac
}
complete -F _apt_repo_guard_completions apt-repo-guard
"""

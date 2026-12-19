"""Progressive-disclosure trilingual desktop GUI (GTK3 with Tkinter fallback) for apt-repo-guard.

- Default language is English ('en') with instant 1-click EN / RU / HY switching in the header bar.
- Clear "What To Do" guide card + 1 obvious main button; advanced tools stay neatly in More Options.
- Prefers passwordless `sudo -n` (default Raspberry Pi OS) before falling back to `pkexec`.
- Calls the exact same scriptable CLI engine (--yes) in a background thread so UI never freezes.
- Pure Python 3.6+ stdlib + optional pre-installed GTK3 (`gi`) or Tkinter (`tkinter`).
"""

import atexit
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from typing import Dict, List, Optional, Tuple

from . import BUNDLE_CLI_BYTES, BUNDLE_PATH, __version__
from .backup import BackupManager
from .distro import detect_system_profile
from .i18n import LANG_BUTTON_LABELS, SUPPORTED_LANGS, load_saved_lang, normalize_lang, save_lang, tr
from .selfinstall import inspect_installed, version_tuple


class RepoGuardController(object):
    """Bridge between the desktop GUI and the scriptable apt-repo-guard CLI engine."""

    def __init__(self, root_dir="/"):
        # type: (str) -> None
        self.root_dir = root_dir
        self._nopasswd_sudo = None  # type: Optional[bool]
        self._temp_cli = None  # type: Optional[str]

    def has_passwordless_sudo(self):
        # type: () -> bool
        if self._nopasswd_sudo is not None:
            return self._nopasswd_sudo
        if self.root_dir != "/" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            self._nopasswd_sudo = True
        elif shutil.which("sudo"):
            try:
                proc = subprocess.run(
                    ["sudo", "-n", "true"],
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    universal_newlines=True,
                    timeout=3,
                )
                self._nopasswd_sudo = proc.returncode == 0
            except (OSError, subprocess.SubprocessError):
                self._nopasswd_sudo = False
        else:
            self._nopasswd_sudo = False
        return self._nopasswd_sudo

    def cli_executable(self):
        # type: () -> List[str]
        """Return command prefix invoking the CLI bundle or installed binary (zero PYTHONPATH)."""
        if BUNDLE_PATH and os.path.isfile(str(BUNDLE_PATH)):
            return [sys.executable, "-B", str(BUNDLE_PATH)]
        if BUNDLE_CLI_BYTES:
            if not self._temp_cli or not os.path.isfile(self._temp_cli):
                fd, tmp = tempfile.mkstemp(prefix="apt-repo-guard-cli-", suffix=".sh")
                with os.fdopen(fd, "wb") as fh:
                    fh.write(BUNDLE_CLI_BYTES)
                os.chmod(tmp, 0o700)
                self._temp_cli = tmp
                atexit.register(self._cleanup_temp_cli)
            return [sys.executable, "-B", self._temp_cli]
        for cand in (
            os.path.join(self.root_dir, "usr", "local", "bin", "apt-repo-guard"),
            os.path.join(self.root_dir, "usr", "bin", "apt-repo-guard"),
        ):
            if os.path.isfile(cand):
                return [sys.executable, "-B", cand]
        here = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
        src_launcher = os.path.join(here, "apt-repo-guard")
        if os.path.isfile(src_launcher):
            return [sys.executable, "-B", src_launcher]
        return [sys.executable, "-B", os.path.realpath(sys.argv[0])]

    def _cleanup_temp_cli(self):
        # type: () -> None
        if self._temp_cli and os.path.isfile(self._temp_cli):
            try:
                os.unlink(self._temp_cli)
            except OSError:
                pass
            self._temp_cli = None

    def wrap_privileged(self, cmd):
        # type: (List[str]) -> List[str]
        if self.root_dir != "/" or (hasattr(os, "geteuid") and os.geteuid() == 0):
            return cmd
        if self.has_passwordless_sudo():
            return ["sudo", "-n"] + cmd
        if shutil.which("pkexec"):
            return ["pkexec"] + cmd
        if shutil.which("sudo"):
            return ["sudo", "-n"] + cmd
        return cmd

    def get_state(self):
        # type: () -> Dict[str, object]
        profile = detect_system_profile(root_dir=self.root_dir)
        bm = BackupManager(root_dir=self.root_dir)
        inst = inspect_installed("apt-repo-guard", "apt_repo_guard", root_dir=self.root_dir)
        layout = str(inst.get("layout", "none"))
        old_ver = str(inst.get("version", ""))
        needs_install = layout in ("none", "legacy") or (
            layout == "single-file" and version_tuple(__version__) > version_tuple(old_ver)
        )

        auto_blocked = False
        try:
            from .autoupdate import inspect_autoupdate_state

            st = inspect_autoupdate_state(root_dir=self.root_dir)
            auto_blocked = bool(st.get("is_blocked"))
        except Exception:
            auto_blocked = False

        return {
            "system": "{} ({})".format(profile.pretty_name, profile.primary_arch or "?"),
            "is_ubuntu": profile.distro_id == "ubuntu",
            "auto_blocked": auto_blocked,
            "baseline_sealed": bm.has_sealed_baseline(),
            "layout": layout,
            "installed_version": old_ver,
            "bundled_version": __version__,
            "needs_install": needs_install,
            "has_bundle": bool(BUNDLE_PATH or BUNDLE_CLI_BYTES),
        }

    def run_cli(self, sub_args, privileged=False, timeout=240):
        # type: (List[str], bool, int) -> Tuple[bool, str, str]
        cmd = self.cli_executable() + ["--no-color"] + sub_args
        if self.root_dir != "/":
            cmd.extend(["--root", self.root_dir])
        full = self.wrap_privileged(cmd) if privileged else cmd
        used_pkexec = bool(full and full[0] == "pkexec")
        env = os.environ.copy()
        env["NO_COLOR"] = "1"
        try:
            proc = subprocess.run(
                full,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                universal_newlines=True,
                timeout=timeout,
                env=env,
            )
        except subprocess.TimeoutExpired:
            return False, "timeout", "Command timed out."
        except OSError as exc:
            return False, "oserror", str(exc)

        out = (proc.stdout or "").strip()
        if used_pkexec and proc.returncode in (126, 127):
            return False, "cancelled", out
        return proc.returncode == 0, ("ok" if proc.returncode == 0 else "error"), out


def _run_gtk(controller, initial_lang):
    # type: (RepoGuardController, str) -> int
    import gi

    gi.require_version("Gtk", "3.0")
    from gi.repository import GLib, Gtk

    class AppWindow(Gtk.Window):
        def __init__(self):
            Gtk.Window.__init__(self, title=tr(initial_lang, "app_title"))
            self.set_default_size(620, 520)
            self.set_border_width(14)
            self.set_position(Gtk.WindowPosition.CENTER)
            self.lang = normalize_lang(initial_lang)
            self.busy = False
            self.state = {}  # type: Dict[str, object]
            self.lang_buttons = {}  # type: Dict[str, Gtk.ToggleButton]

            root_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
            self.add(root_box)

            # Header: Title + instant EN / RU / HY language switcher
            hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            self.lbl_title = Gtk.Label(xalign=0)
            self.lbl_sub = Gtk.Label(xalign=0)
            self.lbl_sub.set_line_wrap(True)
            title_box.pack_start(self.lbl_title, False, False, 0)
            title_box.pack_start(self.lbl_sub, False, False, 0)
            hdr.pack_start(title_box, True, True, 0)

            lang_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
            lang_box.get_style_context().add_class("linked")
            for code in SUPPORTED_LANGS:
                btn = Gtk.ToggleButton(label=code.upper())
                btn.set_tooltip_text(LANG_BUTTON_LABELS[code])
                btn.set_active(code == self.lang)
                btn.connect("toggled", self._on_lang_toggled, code)
                lang_box.pack_start(btn, False, False, 0)
                self.lang_buttons[code] = btn
            hdr.pack_end(lang_box, False, False, 0)
            root_box.pack_start(hdr, False, False, 0)

            root_box.pack_start(Gtk.Separator(orientation=Gtk.Orientation.HORIZONTAL), False, False, 0)

            # Guide Card ("What To Do")
            self.guide_frame = Gtk.Frame()
            gbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            gbox.set_border_width(10)
            self.lbl_guide = Gtk.Label(xalign=0)
            self.lbl_guide.set_line_wrap(True)
            gbox.pack_start(self.lbl_guide, False, False, 0)
            self.guide_frame.add(gbox)
            root_box.pack_start(self.guide_frame, False, False, 0)

            # Status Card
            self.status_frame = Gtk.Frame()
            grid = Gtk.Grid(column_spacing=12, row_spacing=5)
            grid.set_border_width(10)
            self.status_frame.add(grid)

            self.stat_labels = {}  # type: Dict[str, Tuple[Gtk.Label, Gtk.Label]]
            for idx, key in enumerate(("lbl_system", "lbl_autoupdate", "lbl_backup", "lbl_cli")):
                k_lbl = Gtk.Label(xalign=0)
                v_lbl = Gtk.Label(xalign=0)
                v_lbl.set_line_wrap(True)
                grid.attach(k_lbl, 0, idx, 1, 1)
                grid.attach(v_lbl, 1, idx, 1, 1)
                self.stat_labels[key] = (k_lbl, v_lbl)
            root_box.pack_start(self.status_frame, False, False, 0)

            # ONE clear primary CTA button + plain 1-line hint right under it
            self.btn_primary = Gtk.Button()
            self.btn_primary.set_size_request(-1, 46)
            self.btn_primary.get_style_context().add_class("suggested-action")
            self.btn_primary.connect("clicked", self._on_primary)
            root_box.pack_start(self.btn_primary, False, False, 0)

            self.lbl_primary_hint = Gtk.Label()
            self.lbl_primary_hint.set_line_wrap(True)
            self.lbl_primary_hint.set_halign(Gtk.Align.CENTER)
            self.lbl_primary_hint.get_style_context().add_class("dim-label")
            root_box.pack_start(self.lbl_primary_hint, False, False, 0)

            # Live feedback banner
            self.lbl_feedback = Gtk.Label(xalign=0)
            self.lbl_feedback.set_line_wrap(True)
            root_box.pack_start(self.lbl_feedback, False, False, 0)

            # Collapsible "More options" expander (keeps initial view clean & obvious)
            self.more_expander = Gtk.Expander()
            self.more_expander.set_expanded(False)
            more_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            more_box.set_margin_top(6)

            mrow1 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.btn_diagnose = Gtk.Button()
            self.btn_diagnose.connect("clicked", self._on_diagnose)
            self.btn_reapply = Gtk.Button()
            self.btn_reapply.connect("clicked", self._on_apply)
            self.btn_install = Gtk.Button()
            self.btn_install.connect("clicked", self._on_install_cli)
            mrow1.pack_start(self.btn_diagnose, True, True, 0)
            mrow1.pack_start(self.btn_reapply, True, True, 0)
            mrow1.pack_start(self.btn_install, True, True, 0)
            more_box.pack_start(mrow1, False, False, 0)

            mrow2 = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            self.btn_restore = Gtk.Button()
            self.btn_restore.connect("clicked", self._on_restore)
            self.btn_uninstall = Gtk.Button()
            self.btn_uninstall.connect("clicked", self._on_uninstall)
            self.btn_refresh = Gtk.Button()
            self.btn_refresh.connect("clicked", lambda _b: self._refresh_state())
            mrow2.pack_start(self.btn_restore, True, True, 0)
            mrow2.pack_start(self.btn_uninstall, True, True, 0)
            mrow2.pack_start(self.btn_refresh, False, False, 0)
            more_box.pack_start(mrow2, False, False, 0)

            self.more_expander.add(more_box)
            root_box.pack_start(self.more_expander, False, False, 0)

            # Collapsible Technical Details / Log
            self.expander = Gtk.Expander()
            self.expander.set_expanded(False)
            sw = Gtk.ScrolledWindow()
            sw.set_min_content_height(130)
            self.log_view = Gtk.TextView()
            self.log_view.set_editable(False)
            self.log_view.set_monospace(True)
            sw.add(self.log_view)
            self.expander.add(sw)
            root_box.pack_start(self.expander, True, True, 0)

            self.connect("destroy", Gtk.main_quit)
            self._apply_language()
            self._refresh_state()

        def _on_lang_toggled(self, btn, code):
            if not btn.get_active():
                if self.lang == code:
                    btn.set_active(True)
                return
            self.lang = save_lang(code)
            for other, obtn in self.lang_buttons.items():
                if other != code and obtn.get_active():
                    obtn.set_active(False)
            self._apply_language()
            self._refresh_state()

        def _apply_language(self):
            L = self.lang
            self.set_title("{} v{}".format(tr(L, "app_title"), __version__))
            self.lbl_title.set_markup("<b><big>{}</big></b>  <small>v{}</small>".format(tr(L, "app_title"), __version__))
            self.lbl_sub.set_text(tr(L, "app_subtitle"))
            self.guide_frame.set_label(" " + tr(L, "guide_heading") + " ")
            self.status_frame.set_label(" " + tr(L, "status_heading") + " ")
            for key, (k_lbl, _) in self.stat_labels.items():
                k_lbl.set_markup("<b>{}</b>".format(tr(L, key)))
            self.btn_diagnose.set_label(tr(L, "btn_diagnose"))
            self.btn_reapply.set_label(tr(L, "btn_reapply"))
            self.btn_restore.set_label(tr(L, "btn_restore"))
            self.btn_uninstall.set_label(tr(L, "btn_uninstall"))
            self.btn_refresh.set_label(tr(L, "btn_refresh"))
            self.more_expander.set_label(tr(L, "more_options"))
            self.expander.set_label(tr(L, "details_title"))
            if not self.busy:
                self.lbl_feedback.set_text(tr(L, "ready_hint"))

        def _refresh_state(self):
            L = self.lang
            st = controller.get_state()
            self.state = st
            self.stat_labels["lbl_system"][1].set_text(str(st["system"]))
            if st["layout"] == "deb":
                cli_txt = tr(L, "val_installed_deb", ver=st["installed_version"] or st["bundled_version"])
            elif st["layout"] == "none":
                cli_txt = tr(L, "val_not_installed")
            elif st["layout"] == "legacy":
                cli_txt = tr(L, "val_legacy", new=st["bundled_version"])
            elif st["needs_install"]:
                cli_txt = tr(L, "val_outdated_v", old=st["installed_version"], new=st["bundled_version"])
            else:
                cli_txt = tr(L, "val_installed_v", ver=st["installed_version"] or st["bundled_version"])
            self.stat_labels["lbl_cli"][1].set_text(cli_txt)

            if not st["is_ubuntu"]:
                auto_txt = tr(L, "val_auto_na")
            elif st["auto_blocked"]:
                auto_txt = tr(L, "val_auto_off")
            else:
                auto_txt = tr(L, "val_auto_active")
            self.stat_labels["lbl_autoupdate"][1].set_text(auto_txt)
            self.stat_labels["lbl_backup"][1].set_text(
                tr(L, "val_backup_sealed") if st["baseline_sealed"] else tr(L, "val_backup_none")
            )

            if st["baseline_sealed"]:
                self.lbl_guide.set_text(tr(L, "guide_after"))
                self.btn_primary.set_label(tr(L, "btn_diagnose"))
                self.lbl_primary_hint.set_text(tr(L, "primary_hint_after"))
                self.btn_diagnose.hide()
                self.btn_reapply.show()
            else:
                self.lbl_guide.set_text(
                    tr(L, "guide_before_ubuntu" if st["is_ubuntu"] else "guide_before_other")
                )
                self.btn_primary.set_label(
                    tr(L, "btn_apply" if st["is_ubuntu"] else "btn_apply_other")
                )
                self.lbl_primary_hint.set_text(tr(L, "primary_hint_before"))
                self.btn_diagnose.show()
                self.btn_reapply.hide()

            show_install = bool(st["has_bundle"]) and st["layout"] != "deb"
            self.btn_install.set_label(
                tr(L, "btn_update" if st["layout"] != "none" else "btn_install", ver=st["bundled_version"])
            )
            self.btn_install.set_visible(show_install)
            self.btn_install.set_sensitive((not self.busy) and show_install)
            self.btn_restore.set_sensitive((not self.busy) and bool(st["baseline_sealed"]))

        def _set_busy(self, busy):
            self.busy = busy
            for b in (
                self.btn_primary,
                self.btn_diagnose,
                self.btn_reapply,
                self.btn_install,
                self.btn_restore,
                self.btn_uninstall,
                self.btn_refresh,
            ):
                b.set_sensitive(not busy)
            if busy:
                self.lbl_feedback.set_text(tr(self.lang, "working"))

        def _confirm(self, title_key, msg_key):
            dlg = Gtk.MessageDialog(
                transient_for=self,
                flags=0,
                message_type=Gtk.MessageType.QUESTION,
                buttons=Gtk.ButtonsType.NONE,
                text=tr(self.lang, title_key),
            )
            dlg.format_secondary_text(tr(self.lang, msg_key))
            dlg.add_button(tr(self.lang, "btn_cancel"), Gtk.ResponseType.CANCEL)
            dlg.add_button(tr(self.lang, "btn_yes"), Gtk.ResponseType.OK)
            resp = dlg.run()
            dlg.destroy()
            return resp == Gtk.ResponseType.OK

        def _run_bg(self, sub_args, privileged=False):
            self._set_busy(True)

            def worker():
                ok, status, output = controller.run_cli(sub_args, privileged=privileged)
                GLib.idle_add(self._on_done, ok, status, output)

            threading.Thread(target=worker, daemon=True).start()

        def _on_done(self, ok, status, output):
            self._set_busy(False)
            self.log_view.get_buffer().set_text(output or "")
            if status == "cancelled":
                self.lbl_feedback.set_text(tr(self.lang, "auth_cancelled"))
            elif ok:
                self.lbl_feedback.set_text(tr(self.lang, "done_ok"))
            else:
                self.lbl_feedback.set_text(tr(self.lang, "done_err"))
                self.expander.set_expanded(True)
            self._refresh_state()

        def _on_primary(self, _btn):
            if self.state.get("baseline_sealed"):
                self._on_diagnose(_btn)
            else:
                self._on_apply(_btn)

        def _on_diagnose(self, _btn):
            self.expander.set_expanded(True)
            self._run_bg(["diagnose", "--check-apt-output"], privileged=False)

        def _on_apply(self, _btn):
            if self._confirm("confirm_apply_title", "confirm_apply_msg"):
                self._run_bg(["apply", "--yes"], privileged=True)

        def _on_install_cli(self, _btn):
            self._run_bg(["install-cli", "--yes"], privileged=True)

        def _on_restore(self, _btn):
            if self._confirm("confirm_restore_title", "confirm_restore_msg"):
                self._run_bg(["restore", "--yes"], privileged=True)

        def _on_uninstall(self, _btn):
            if self._confirm("confirm_uninstall_title", "confirm_uninstall_msg"):
                self._run_bg(["uninstall", "--yes"], privileged=True)

    win = AppWindow()
    win.show_all()
    win._refresh_state()
    Gtk.main()
    return 0


def _run_tk(controller, initial_lang):
    # type: (RepoGuardController, str) -> int
    import tkinter as tk
    from tkinter import messagebox, scrolledtext, ttk

    root = tk.Tk()
    root.geometry("640x560")
    lang_var = tk.StringVar(value=normalize_lang(initial_lang))
    busy = [False]
    cur_state = {}  # type: Dict[str, object]
    more_open = [False]

    top = ttk.Frame(root, padding=12)
    top.pack(fill="both", expand=True)

    hdr = ttk.Frame(top)
    hdr.pack(fill="x", pady=(0, 8))
    title_col = ttk.Frame(hdr)
    title_col.pack(side="left", fill="x", expand=True)
    lbl_title = ttk.Label(title_col, font=("TkDefaultFont", 13, "bold"))
    lbl_title.pack(anchor="w")
    lbl_sub = ttk.Label(title_col, wraplength=440)
    lbl_sub.pack(anchor="w")

    lang_col = ttk.Frame(hdr)
    lang_col.pack(side="right")

    guide_frame = ttk.LabelFrame(top, padding=10)
    guide_frame.pack(fill="x", pady=(0, 6))
    lbl_guide = ttk.Label(guide_frame, wraplength=580, justify="left")
    lbl_guide.pack(anchor="w", fill="x")

    status_frame = ttk.LabelFrame(top, padding=10)
    status_frame.pack(fill="x", pady=(0, 6))
    stat_labels = {}  # type: Dict[str, Tuple[ttk.Label, ttk.Label]]
    for idx, key in enumerate(("lbl_system", "lbl_autoupdate", "lbl_backup", "lbl_cli")):
        kl = ttk.Label(status_frame, font=("TkDefaultFont", 9, "bold"))
        vl = ttk.Label(status_frame, wraplength=400)
        kl.grid(row=idx, column=0, sticky="w", padx=(0, 12), pady=2)
        vl.grid(row=idx, column=1, sticky="w", pady=2)
        stat_labels[key] = (kl, vl)

    btn_primary = tk.Button(
        top,
        font=("TkDefaultFont", 10, "bold"),
        bg="#1976d2",
        fg="white",
        activebackground="#1565c0",
        activeforeground="white",
        pady=8,
        cursor="hand2",
    )
    btn_primary.pack(fill="x", pady=(4, 2))
    lbl_primary_hint = ttk.Label(top, wraplength=580, justify="center")
    lbl_primary_hint.pack(fill="x", pady=(0, 6))

    lbl_feedback = ttk.Label(top, wraplength=580)
    lbl_feedback.pack(fill="x", pady=(2, 6))

    # Collapsible More Options
    more_wrap = ttk.Frame(top)
    more_wrap.pack(fill="x", pady=(0, 4))
    btn_more_toggle = ttk.Button(more_wrap)
    btn_more_toggle.pack(anchor="w")
    more_inner = ttk.Frame(more_wrap)

    mrow1 = ttk.Frame(more_inner)
    mrow1.pack(fill="x", pady=3)
    btn_diagnose = ttk.Button(mrow1)
    btn_reapply = ttk.Button(mrow1)
    btn_install = ttk.Button(mrow1)

    mrow2 = ttk.Frame(more_inner)
    mrow2.pack(fill="x", pady=3)
    btn_restore = ttk.Button(mrow2)
    btn_restore.pack(side="left", fill="x", expand=True, padx=(0, 4))
    btn_uninstall = ttk.Button(mrow2)
    btn_uninstall.pack(side="left", fill="x", expand=True, padx=4)
    btn_refresh = ttk.Button(mrow2)
    btn_refresh.pack(side="left", padx=(4, 0))

    def update_more_btn():
        L = lang_var.get()
        btn_more_toggle.configure(text=tr(L, "more_options_open" if more_open[0] else "more_options_closed"))

    def toggle_more():
        more_open[0] = not more_open[0]
        if more_open[0]:
            more_inner.pack(fill="x", pady=(4, 0))
        else:
            more_inner.pack_forget()
        update_more_btn()

    btn_more_toggle.configure(command=toggle_more)

    log_shown = [False]
    btn_details = ttk.Button(top)
    btn_details.pack(anchor="w")
    log_box = scrolledtext.ScrolledText(top, height=8, state="disabled")

    def toggle_log(force_open=None):
        want = (not log_shown[0]) if force_open is None else bool(force_open)
        log_shown[0] = want
        if want:
            log_box.pack(fill="both", expand=True, pady=(4, 0))
        else:
            log_box.pack_forget()

    btn_details.configure(command=toggle_log)

    def apply_lang():
        L = lang_var.get()
        root.title("{} v{}".format(tr(L, "app_title"), __version__))
        lbl_title.configure(text="{} v{}".format(tr(L, "app_title"), __version__))
        lbl_sub.configure(text=tr(L, "app_subtitle"))
        guide_frame.configure(text=tr(L, "guide_heading"))
        status_frame.configure(text=tr(L, "status_heading"))
        for key, (kl, _) in stat_labels.items():
            kl.configure(text=tr(L, key) + ":")
        btn_diagnose.configure(text=tr(L, "btn_diagnose"))
        btn_reapply.configure(text=tr(L, "btn_reapply"))
        btn_restore.configure(text=tr(L, "btn_restore"))
        btn_uninstall.configure(text=tr(L, "btn_uninstall"))
        btn_refresh.configure(text=tr(L, "btn_refresh"))
        btn_details.configure(text=tr(L, "details_title"))
        update_more_btn()
        if not busy[0]:
            lbl_feedback.configure(text=tr(L, "ready_hint"))

    def refresh_state():
        L = lang_var.get()
        st = controller.get_state()
        cur_state.clear()
        cur_state.update(st)
        stat_labels["lbl_system"][1].configure(text=str(st["system"]))
        if st["layout"] == "deb":
            cli_txt = tr(L, "val_installed_deb", ver=st["installed_version"] or st["bundled_version"])
        elif st["layout"] == "none":
            cli_txt = tr(L, "val_not_installed")
        elif st["layout"] == "legacy":
            cli_txt = tr(L, "val_legacy", new=st["bundled_version"])
        elif st["needs_install"]:
            cli_txt = tr(L, "val_outdated_v", old=st["installed_version"], new=st["bundled_version"])
        else:
            cli_txt = tr(L, "val_installed_v", ver=st["installed_version"] or st["bundled_version"])
        stat_labels["lbl_cli"][1].configure(text=cli_txt)
        auto_txt = tr(L, "val_auto_na") if not st["is_ubuntu"] else tr(L, "val_auto_off" if st["auto_blocked"] else "val_auto_active")
        stat_labels["lbl_autoupdate"][1].configure(text=auto_txt)
        stat_labels["lbl_backup"][1].configure(text=tr(L, "val_backup_sealed" if st["baseline_sealed"] else "val_backup_none"))

        for w in (btn_diagnose, btn_reapply, btn_install):
            w.pack_forget()
        if st["baseline_sealed"]:
            lbl_guide.configure(text=tr(L, "guide_after"))
            btn_primary.configure(text=tr(L, "btn_diagnose"))
            lbl_primary_hint.configure(text=tr(L, "primary_hint_after"))
            btn_reapply.pack(side="left", fill="x", expand=True, padx=(0, 4))
        else:
            lbl_guide.configure(text=tr(L, "guide_before_ubuntu" if st["is_ubuntu"] else "guide_before_other"))
            btn_primary.configure(text=tr(L, "btn_apply" if st["is_ubuntu"] else "btn_apply_other"))
            lbl_primary_hint.configure(text=tr(L, "primary_hint_before"))
            btn_diagnose.pack(side="left", fill="x", expand=True, padx=(0, 4))

        show_install = bool(st["has_bundle"]) and st["layout"] != "deb"
        btn_install.configure(text=tr(L, "btn_update" if st["layout"] != "none" else "btn_install", ver=st["bundled_version"]))
        if show_install:
            btn_install.pack(side="left", fill="x", expand=True, padx=(4, 0))
        btn_install.configure(state="normal" if (not busy[0] and show_install) else "disabled")
        btn_restore.configure(state="normal" if (not busy[0] and st["baseline_sealed"]) else "disabled")

    def set_lang(code):
        lang_var.set(save_lang(code))
        apply_lang()
        refresh_state()

    for code in SUPPORTED_LANGS:
        ttk.Button(lang_col, text=code.upper(), width=4, command=lambda c=code: set_lang(c)).pack(side="left", padx=2)

    def set_busy(val):
        busy[0] = val
        st = "disabled" if val else "normal"
        for b in (btn_primary, btn_diagnose, btn_reapply, btn_install, btn_restore, btn_uninstall, btn_refresh):
            b.configure(state=st)
        if val:
            lbl_feedback.configure(text=tr(lang_var.get(), "working"))

    def run_bg(sub_args, privileged=False):
        set_busy(True)

        def finish(ok, status, output):
            set_busy(False)
            log_box.configure(state="normal")
            log_box.delete("1.0", "end")
            log_box.insert("1.0", output or "")
            log_box.configure(state="disabled")
            if status == "cancelled":
                lbl_feedback.configure(text=tr(lang_var.get(), "auth_cancelled"))
            elif ok:
                lbl_feedback.configure(text=tr(lang_var.get(), "done_ok"))
            else:
                lbl_feedback.configure(text=tr(lang_var.get(), "done_err"))
                toggle_log(True)
            refresh_state()

        def worker():
            ok, status, output = controller.run_cli(sub_args, privileged=privileged)
            root.after(0, lambda: finish(ok, status, output))

        threading.Thread(target=worker, daemon=True).start()

    def on_primary():
        if cur_state.get("baseline_sealed"):
            toggle_log(True)
            run_bg(["diagnose", "--check-apt-output"], privileged=False)
        else:
            if messagebox.askyesno(tr(lang_var.get(), "confirm_apply_title"), tr(lang_var.get(), "confirm_apply_msg")):
                run_bg(["apply", "--yes"], privileged=True)

    btn_primary.configure(command=on_primary)
    btn_diagnose.configure(command=lambda: (toggle_log(True), run_bg(["diagnose", "--check-apt-output"], privileged=False)))
    btn_reapply.configure(command=lambda: messagebox.askyesno(tr(lang_var.get(), "confirm_apply_title"), tr(lang_var.get(), "confirm_apply_msg")) and run_bg(["apply", "--yes"], privileged=True))
    btn_install.configure(command=lambda: run_bg(["install-cli", "--yes"], privileged=True))
    btn_restore.configure(command=lambda: messagebox.askyesno(tr(lang_var.get(), "confirm_restore_title"), tr(lang_var.get(), "confirm_restore_msg")) and run_bg(["restore", "--yes"], privileged=True))
    btn_uninstall.configure(command=lambda: messagebox.askyesno(tr(lang_var.get(), "confirm_uninstall_title"), tr(lang_var.get(), "confirm_uninstall_msg")) and run_bg(["uninstall", "--yes"], privileged=True))
    btn_refresh.configure(command=refresh_state)

    apply_lang()
    refresh_state()
    root.mainloop()
    return 0


def launch_gui(lang=None, root_dir="/"):
    # type: (Optional[str], str) -> int
    chosen = normalize_lang(lang) if lang else load_saved_lang()
    controller = RepoGuardController(root_dir=root_dir)
    try:
        return _run_gtk(controller, chosen)
    except Exception:
        pass
    try:
        return _run_tk(controller, chosen)
    except Exception as exc:
        sys.stderr.write("ERROR: Could not open desktop GUI ({}). Use CLI mode instead: apt-repo-guard --help\n".format(exc))
        return 1

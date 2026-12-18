# Armath Repo Guard (`armath-repo-guard`)

Standalone Linux utility for **Ubuntu** (`18.04 bionic` and newer/older releases) and **Raspberry Pi / Raspbian / Debian** (`10 buster` and newer/older releases).

- **Zero dependencies & zero `PYTHONPATH`:** Uses only Python 3.6+ standard library (`Ubuntu 18.04` ships Python `3.6.9`; `Raspbian 10` ships Python `3.7.3`) — works even when `apt` is currently broken!
- **Best-practice Terminal UX (`v0.2.0`):** Run `sudo ./armath-repo-guard` with no arguments for a guided interactive TTY menu, or script any subcommand cleanly with `--json`, `--yes` (`-y`), `-q`/`-v`, `--no-color` / `NO_COLOR`, automatic ASCII fallback on `LC_ALL=C`/`TERM=dumb`, live HTTP probe progress, Before→After diff preview with `[Y/n]` confirmation, Problem/Why/Fix error boxes, semantic exit codes (`0/1/2/3/4/130`), and `bash` tab completion.
- **Never guesses:** Probes every repository URL live over HTTP/HTTPS before touching a single line, and refuses to modify anything if the computer is offline.
- **High-safety immutable baseline & rollback:** The very first `apply` seals an **immutable `baseline`** backup (never overwritten or shadowed even if you run `apply` or `install.sh` 2, 3, or 10 times!), runs `apt-get update` afterward to verify health, **automatically rolls back** on errors, and makes `sudo ./armath-repo-guard restore` return the true original pre-install state without ever deleting backups.
- **Stops Ubuntu's stuck shutdown updates (Ubuntu-only by default):** Eliminates Ubuntu's repeating *"Install pending software updates"* / `unattended-upgrade-shutdown` shutdown loop (clears stuck `/system-update` & PackageKit staged markers, sets `InstallOnShutdown "false"`, hides the GNOME shutdown update checkbox via Polkit, disables GNOME Software background downloads, and turns off `apt-daily`/`unattended-upgrades` timers). Leaves Raspbian/Debian auto-updates untouched by default, never runs `apt upgrade`, and never modifies `Chromium 78` or `Google Chrome 77`.

---

## Quick Usage on Ubuntu PC (`armath-pc`) or Raspberry Pi (`armathpi`)

### 1. Copy the folder to the Linux computer (from Windows PowerShell or USB)
```powershell
scp -r apps\armath-repo-guard armath@192.168.1.52:~/
scp -r apps\armath-repo-guard pi@192.168.1.100:~/
```

### 2. Guided Interactive Menu OR Read-Only Diagnose (modifies ZERO files!)
```bash
cd ~/armath-repo-guard
chmod +x armath-repo-guard install.sh uninstall.sh
sudo ./armath-repo-guard                          # Interactive Terminal Menu (on a TTY)
sudo ./armath-repo-guard diagnose --check-apt-output
```

### 3. Apply verified fixes + turn off auto-updates (shows Before→After diff & asks `[Y/n]`)
```bash
sudo ./armath-repo-guard apply
# Unattended / scripted mode:
sudo ./armath-repo-guard apply --yes
```

### 4. Optional: Install system-wide command (`armath-repo-guard` + Bash tab completion)
```bash
sudo ./install.sh
```

### 5. Undo anytime in 1 command
```bash
sudo ./armath-repo-guard restore --list
sudo ./armath-repo-guard restore
```

---

## Subcommands Summary

| Command | What It Does | Modifies Files? |
|---|---|---|
| *(no args on TTY)* | Launches the interactive Terminal Control Panel (Diagnose / Preview / Apply / Restore / Autoupdate / Uninstall) | Only on chosen action |
| `diagnose [--check-apt-output] [--json]` | Shows OS, arch, foreign archs, clock sanity, dpkg locks, live HTTP probe of every repo line, and plain-English explanation of `apt-get update` messages | **No** (read-only) |
| `apply [--dry-run] [--yes] [--disable-dead-ppas]` | Shows Before→After diff + asks `[Y/n]`, seals immutable baseline, fixes verified broken mirrors, removes unused bogus `armv7l` arch, disables Ubuntu auto-updates, verifies `apt-get update` (auto-rolls back on error) | Yes (unless `--dry-run`) |
| `fix-repos [--dry-run] [--yes]` | Same safe mirror repair & verification without changing auto-update settings | Yes (unless `--dry-run`) |
| `autoupdate {off\|on\|status} [--json]` | Turns background auto-updates off, back on, or shows status (Ubuntu-only by default; use `--force` on Debian/Raspbian) | Only for `off`/`on` |
| `protect [--hold PKG ...]` | Prints installed browser versions; optionally freezes (`apt-mark hold`) specific packages (**OFF by default**) | Only if `--hold`/`--unhold` passed |
| `restore [--list\|BACKUP_ID] [--json] [--yes]` | Lists backups or restores exact SHA-256 verified original baseline files, `dconf`, and systemd timer states | Yes (unless `--list`) |
| `completion bash` | Prints a `bash` tab-completion script (`install.sh` installs it to `/etc/bash_completion.d/armath-repo-guard`) | **No** |
| `uninstall [--purge-backups] [--yes]` | Restores active baseline and removes `/opt/armath-repo-guard`, `/usr/local/bin/armath-repo-guard`, and Bash completion (also `sudo ./uninstall.sh`) | Yes |

### Global Flags & Exit Codes

- **Global flags:** `--color`, `--no-color` (also respects `NO_COLOR` & `TERM=dumb`), `-q`/`--quiet`, `-v`/`--verbose`, `-y`/`--yes`, `--json` (on read-only commands), `-V`/`--version`, `-h`/`--help`.
- **Exit codes:** `0` OK, `1` Runtime / APT error, `2` Usage error, `3` Permission denied (needs `sudo`), `4` Offline / network check failed, `130` Interrupted (`Ctrl+C`).

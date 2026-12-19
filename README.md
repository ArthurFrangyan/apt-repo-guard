# Armath Repo Guard (`armath-repo-guard`)

Standalone Linux utility for **Ubuntu** (`18.04 bionic` and newer/older releases) and **Raspberry Pi / Raspbian / Debian** (`10 buster` and newer/older releases).

- **Dual Single-File Releases (`v0.4.0`, matching `https-time-sync`):**
  - **Double-Click GUI App (`Armath-Repo-Guard-v0.4.0.desktop`):** For everyday users (no terminal or English needed!). Includes localized `.desktop` metadata (`EN` / `RU` / `HY`) and a **1-click `EN | RU | HY` switcher** right in the header (defaults to English), GTK3 + Tkinter fallback, passwordless `sudo -n` before `pkexec`, and progressive-disclosure log drawer.
  - **Automation-First CLI (`armath-repo-guard-v0.4.0.sh`):** Strictly English, `git`-standard (`--help`, `help <cmd>`, `-n`/`-y`/`-q`/`-v`/`-V`, flags before or after subcommands, concise `Did you mean` typo hints), 100% runnable by other scripts without hanging, runs via `bash`/`sh`/`python3`/`./` from USB/FAT32 without `chmod +x`, SHA-256 verified in-memory loader (zero temp files).
- **Zero dependencies & zero `PYTHONPATH`:** Uses only Python 3.6+ standard library (`Ubuntu 18.04` ships Python `3.6.9`; `Raspbian 10` ships Python `3.7.3`) — works even when `apt` is currently broken!
- **Best-practice Terminal UX:** Run `bash armath-repo-guard-v0.3.1.sh` (even **without `sudo`**!) for a looping interactive menu that shows live installed status, picks the smart default action, and auto-elevates with `sudo` only for privileged commands — or script any subcommand cleanly with `--json`, `--yes` (`-y`), `-q`/`-v`, `--no-color` / `NO_COLOR`, automatic ASCII fallback, live HTTP probe progress, Before→After diff preview, Problem/Why/Fix error boxes, semantic exit codes (`0/1/2/3/4/130`), and `bash` tab completion.
- **Never guesses:** Probes every repository URL live over HTTP/HTTPS before touching a single line, and refuses to modify anything if the computer is offline.
- **High-safety immutable baseline & rollback:** The very first `apply` seals an **immutable `baseline`** backup (never overwritten or shadowed even if you run `apply` or `install-cli` 2, 3, or 10 times!), runs `apt-get update` afterward to verify health, **automatically rolls back** on errors, and makes `sudo armath-repo-guard restore` return the true original pre-install state without ever deleting backups.
- **Stops Ubuntu's stuck shutdown updates (Ubuntu-only by default):** Eliminates Ubuntu's repeating *"Install pending software updates"* / `unattended-upgrade-shutdown` shutdown loop (clears stuck `/system-update` & PackageKit staged markers, sets `InstallOnShutdown "false"`, hides the GNOME shutdown update checkbox via Polkit, disables GNOME Software background downloads, and turns off `apt-daily`/`unattended-upgrades` timers). Leaves Raspbian/Debian auto-updates untouched by default, never runs `apt upgrade`, and never modifies `Chromium 78` or `Google Chrome 77`.

---

## Quick Start (Single-File Releases — Recommended)

Build both release files into `dist/v0.4.0/`:
```bash
python3 scripts/build.py
```

| Edition | Best For | Single Release File |
|---|---|---|
| **GUI App (EN / RU / HY)** | Regular users on Ubuntu / Raspberry Pi Desktop (double-click, no terminal) | `dist/v0.4.0/Armath-Repo-Guard-v0.4.0.desktop` |
| **CLI Script (English)** | Automation, other scripts, SSH, headless Pis | `dist/v0.4.0/armath-repo-guard-v0.4.0.sh` |

### Option 1: Double-Click Desktop App (English / Русский / Հայերեն)
1. Copy **`Armath-Repo-Guard-v0.4.0.desktop`** to Desktop, Downloads, or a USB drive.
2. **Double-click** it *(choose **Execute** if asked)*.
3. Default language is **English** — click **`EN`**, **`RU`**, or **`HY`** in the top-right corner anytime to switch instantly!
4. Click **Fix Repositories & Stop Stuck Updates** (or **Install App & Command** to add it to your Applications Menu).

### Option 2: `git`-Style Scriptable CLI (English, Automation-Ready)
```bash
bash armath-repo-guard-v0.4.0.sh                                   # Interactive menu (auto-sudo when needed)
bash armath-repo-guard-v0.4.0.sh help apply                        # Git-style help for any command
bash armath-repo-guard-v0.4.0.sh diagnose --json                   # Machine-readable JSON for other scripts
sudo bash armath-repo-guard-v0.4.0.sh apply -n                     # Dry-run preview (no changes)
sudo bash armath-repo-guard-v0.4.0.sh apply -y                     # Non-interactive script apply
sudo bash armath-repo-guard-v0.4.0.sh install-cli                  # Install `armath-repo-guard` + menu icon + completion
```
*(Copies that ONE file atomically to `/usr/local/bin/armath-repo-guard`, migrates any older `/opt/armath-repo-guard` install, and installs `/etc/bash_completion.d/armath-repo-guard`. Re-running is idempotent and guards against accidental downgrades!)*

### 4. Undo or Uninstall anytime in 1 command
```bash
sudo armath-repo-guard restore --list
sudo armath-repo-guard restore
sudo armath-repo-guard uninstall                  # Restores baseline & removes installed command + completion
```

---

## Deploying Directly From Source (Developers)

```bash
python3 scripts/build.py          # Builds dist/v<VERSION>/armath-repo-guard-v<VERSION>.sh
sudo ./install.sh                 # Builds the single file & installs it to /usr/local/bin/armath-repo-guard
sudo ./uninstall.sh               # Restores baseline & removes installed command
```

---

## Subcommands Summary

| Command | What It Does | Modifies Files? |
|---|---|---|
| *(no args on TTY)* | Launches the interactive Terminal Control Panel (Diagnose / Preview / Apply / Restore / Autoupdate / Install CLI) | Only on chosen action |
| `diagnose [--check-apt-output] [--json]` | Shows OS, arch, foreign archs, clock sanity, dpkg locks, live HTTP probe of every repo line, and plain-English explanation of `apt-get update` messages | **No** (read-only) |
| `apply [--dry-run] [--yes] [--disable-dead-ppas]` | Shows Before→After diff + asks `[Y/n]`, seals immutable baseline, fixes verified broken mirrors, removes unused bogus `armv7l` arch, disables Ubuntu auto-updates, verifies `apt-get update` (auto-rolls back on error) | Yes (unless `--dry-run`) |
| `fix-repos [--dry-run] [--yes]` | Same safe mirror repair & verification without changing auto-update settings | Yes (unless `--dry-run`) |
| `autoupdate {off\|on\|status} [--json]` | Turns background auto-updates off, back on, or shows status (Ubuntu-only by default; use `--force` on Debian/Raspbian) | Only for `off`/`on` |
| `protect [--hold PKG ...]` | Prints installed browser versions; optionally freezes (`apt-mark hold`) specific packages (**OFF by default**) | Only if `--hold`/`--unhold` passed |
| `restore [--list\|BACKUP_ID] [--json] [--yes]` | Lists backups or restores exact SHA-256 verified original baseline files, `dconf`, and systemd timer states | Yes (unless `--list`) |
| `install-cli [--dry-run] [--yes]` | Installs the running single-file release as `/usr/local/bin/armath-repo-guard` + Bash completion (migrates old `/opt` layout) | Yes (unless `--dry-run`) |
| `completion bash` | Prints a `bash` tab-completion script (`install-cli` / `install.sh` installs it to `/etc/bash_completion.d/armath-repo-guard`) | **No** |
| `uninstall [--purge-backups] [--yes]` | Restores active baseline and removes `/usr/local/bin/armath-repo-guard`, legacy `/opt/armath-repo-guard`, and Bash completion | Yes |

### Global Flags & Exit Codes

- **Global flags:** `--color`, `--no-color` (also respects `NO_COLOR` & `TERM=dumb`), `-q`/`--quiet`, `-v`/`--verbose`, `-y`/`--yes`, `--json` (on read-only commands), `-V`/`--version`, `-h`/`--help`.
- **Exit codes:** `0` OK, `1` Runtime / APT error, `2` Usage error, `3` Permission denied (needs `sudo`), `4` Offline / network check failed, `130` Interrupted (`Ctrl+C`).

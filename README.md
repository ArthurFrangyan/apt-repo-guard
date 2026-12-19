# APT Repo Guard (`apt-repo-guard`)

Standalone Linux utility for **Ubuntu** (`18.04 bionic` and newer/older releases) and **Raspberry Pi / Raspbian / Debian** (`10 buster` and newer/older releases).

- **Triple Single-File Releases (`v0.6.2`):**
  - **Native `.deb` Installer (`apt-repo-guard_0.6.2_all.deb` — Recommended for Ubuntu & Raspberry Pi Desktop):** Double-click straight in `Downloads` or USB → click **Install** → **100% trusted icon in the Applications Menu** (zero "Untrusted application" popup, zero `chmod +x`, zero terminal; works offline with `python3` only!).
  - **Portable Double-Click GUI (`APT-Repo-Guard-v0.6.2.desktop`):** Portable USB run-without-install for Raspberry Pi OS (`pcmanfm`); trilingual `EN` (default) / `RU` / `HY` with clear **"What To Do"** guide card + one main button.
  - **Automation-First CLI (`apt-repo-guard-v0.6.2.sh`):** Strictly English, `git`-standard (`--help`, `help <cmd>`, `-n`/`-y`/`-q`/`-v`/`-V`, flags before or after subcommands, concise `Did you mean` typo hints), runs via `bash`/`sh`/`python3`/`./` from USB/FAT32 without `chmod +x`, and opens the GUI anytime with `bash apt-repo-guard-v0.6.2.sh gui`.
- **Zero dependencies & zero `PYTHONPATH`:** Uses only Python 3.6+ standard library (`Ubuntu 18.04` ships Python `3.6.9`; `Raspbian 10` ships Python `3.7.3`) — works even when `apt` is currently broken!
- **Best-practice Terminal UX:** Run `bash apt-repo-guard-v0.6.2.sh` (even **without `sudo`**!) for a looping interactive menu with built-in `[h/?]` Help (`h <cmd>`), `[0/q]` Exit, live installed status, smart defaults, and automatic `sudo` elevation only for privileged commands — or script any subcommand cleanly with `--json`, `--yes` (`-y`), `-q`/`-v`, `--no-color` / `NO_COLOR`, automatic ASCII fallback, live HTTP probe progress, Before→After diff preview, Problem/Why/Fix error boxes, semantic exit codes (`0/1/2/3/4/130`), and `bash` tab completion.
- **Never guesses:** Probes every repository URL live over HTTP/HTTPS before touching a single line, and refuses to modify anything if the computer is offline.
- **High-safety immutable baseline & rollback:** The very first `apply` seals an **immutable `baseline`** backup (never overwritten or shadowed even if you run `apply` or `install-cli` 2, 3, or 10 times!), runs `apt-get update` afterward to verify health, **automatically rolls back** on errors, and makes `sudo apt-repo-guard restore` return the true original pre-install state without ever deleting backups.
- **Stops Ubuntu's stuck shutdown updates (Ubuntu-only by default):** Eliminates Ubuntu's repeating *"Install pending software updates"* / `unattended-upgrade-shutdown` shutdown loop (clears stuck `/system-update` & PackageKit staged markers, sets `InstallOnShutdown "false"`, hides the GNOME shutdown update checkbox via Polkit, disables GNOME Software background downloads, and turns off `apt-daily`/`unattended-upgrades` timers). Leaves Raspbian/Debian auto-updates untouched by default, never runs `apt upgrade`, and never modifies `Chromium 78` or `Google Chrome 77`.

---

## Quick Start (Single-File Releases — Recommended)

Build all 3 release files into `dist/v0.6.2/`:
```bash
python3 scripts/build.py
```

| Edition | Best For | Release File |
|---|---|---|
| **`.deb` Package (Recommended)** | **Ubuntu Desktop & Raspberry Pi Desktop** (double-click in `Downloads`, zero trust prompt!) | `dist/v0.6.2/apt-repo-guard_0.6.2_all.deb` |
| **Portable `.desktop` (EN / RU / HY)** | Raspberry Pi OS USB drive (`pcmanfm`, no install) | `dist/v0.6.2/APT-Repo-Guard-v0.6.2.desktop` |
| **CLI Script (English)** | Automation, other scripts, SSH, headless Pis (or `bash ... gui`) | `dist/v0.6.2/apt-repo-guard-v0.6.2.sh` |

### Option 1: Double-Click `.deb` Installer (Zero Trust Errors on Ubuntu & Pi OS)
1. Double-click **`apt-repo-guard_0.6.2_all.deb`** right in `Downloads` or on a USB drive *(or run `sudo dpkg -i apt-repo-guard_0.6.2_all.deb`)*.
2. Click **Install** and enter your password once.
3. Open **APT Repo Guard** from your **Applications Menu** (trusted automatically!), switch `EN` / `RU` / `HY` in the top-right corner anytime, read the short **"What To Do"** card, and click the big blue button!

### Option 2: Portable GUI Without Installing
- **On Raspberry Pi OS:** Double-click **`APT-Repo-Guard-v0.6.2.desktop`** *(choose Execute)*.
- **On Ubuntu (without moving/trusting `.desktop`):** Run `bash apt-repo-guard-v0.6.2.sh gui` from any folder.

### Option 3: `git`-Style Scriptable CLI (English, Automation-Ready)
```bash
bash apt-repo-guard-v0.6.2.sh                                   # Interactive menu (auto-sudo when needed)
bash apt-repo-guard-v0.6.2.sh help apply                        # Git-style help for any command
bash apt-repo-guard-v0.6.2.sh diagnose --json                   # Machine-readable JSON for other scripts
sudo bash apt-repo-guard-v0.6.2.sh apply -n                     # Dry-run preview (no changes)
sudo bash apt-repo-guard-v0.6.2.sh apply -y                     # Non-interactive script apply
sudo bash apt-repo-guard-v0.6.2.sh install-cli                  # Install `apt-repo-guard` + menu icon + completion
```
*(Copies that ONE file atomically to `/usr/local/bin/apt-repo-guard`, migrates any older `/opt/apt-repo-guard` install, and installs `/etc/bash_completion.d/apt-repo-guard`. Re-running is idempotent and guards against accidental downgrades!)*

### 4. Undo or Uninstall anytime in 1 command
```bash
sudo apt-repo-guard restore --list
sudo apt-repo-guard restore
sudo apt-repo-guard uninstall                  # Restores baseline & removes installed command + completion
```

---

## Deploying Directly From Source (Developers)

```bash
python3 scripts/build.py          # Builds dist/v<VERSION>/apt-repo-guard-v<VERSION>.sh
sudo ./install.sh                 # Builds the single file & installs it to /usr/local/bin/apt-repo-guard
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
| `install-cli [--dry-run] [--yes]` | Installs the running single-file release as `/usr/local/bin/apt-repo-guard` + Bash completion (migrates old `/opt` layout) | Yes (unless `--dry-run`) |
| `completion bash` | Prints a `bash` tab-completion script (`install-cli` / `install.sh` installs it to `/etc/bash_completion.d/apt-repo-guard`) | **No** |
| `uninstall [--purge-backups] [--yes]` | Restores active baseline and removes `/usr/local/bin/apt-repo-guard`, legacy `/opt/apt-repo-guard`, and Bash completion | Yes |

### Global Flags & Exit Codes

- **Global flags:** `--color`, `--no-color` (also respects `NO_COLOR` & `TERM=dumb`), `-q`/`--quiet`, `-v`/`--verbose`, `-y`/`--yes`, `--json` (on read-only commands), `-V`/`--version`, `-h`/`--help`.
- **Exit codes:** `0` OK, `1` Runtime / APT error, `2` Usage error, `3` Permission denied (needs `sudo`), `4` Offline / network check failed, `130` Interrupted (`Ctrl+C`).

---

## License

MIT License — see [LICENSE](LICENSE).

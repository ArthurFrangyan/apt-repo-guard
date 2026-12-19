# Changelog

All notable changes to **APT Repo Guard (`apt-repo-guard`)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

## [0.6.2] - 2026-12-19

### Improved
- **Interactive Menu Help & Exit Ergonomics (`tui.py`, `cli.py`):**
  - Added `[h/?]  Help (CLI commands, flags & examples)` directly in the interactive terminal menu (supports `h`, `?`, `help`, plus focused `h <command>` topic lookup and a Menu Keys legend).
  - Updated the exit row to `[0/q]  Exit` so both numbered-menu (`0`) and Unix-terminal (`q`) users see their preferred exit key upfront.

## [0.6.1] - 2026-12-19

### Improved
- **Best-Practice `sudo` Permission UX (`cli.py`):**
  - Privileged commands now fail fast with exact flag-preserving `sudo ...` copy-paste commands + `-n` (`--dry-run`) preview tip on `stderr` and semantic exit code `3`.
  - When run interactively on a TTY (without `-y`/`--json`), offers a 1-keystroke `Re-run this command with sudo now? [Y/n]` prompt; stays 100% non-blocking when invoked by scripts.
  - `diagnose --check-apt-output` gracefully skips live `apt-get update` when run without `sudo` instead of printing raw dpkg lock permission errors.

## [0.6.0] - 2026-12-19

### Added
- **Native `.deb` Installer Package (`scripts/build.py`, `selfinstall.py`):**
  - `python3 scripts/build.py` now also builds a deterministic, `Architecture: all` Debian/Ubuntu/Raspberry Pi OS package (`dist/v0.6.0/apt-repo-guard_0.6.0_all.deb`) using pure Python stdlib (no `dpkg-deb` needed at build time). Double-clicking it in `Downloads` installs `/usr/bin/apt-repo-guard`, `/usr/share/applications/apt-repo-guard.desktop` (trusted automatically in Applications Menu — zero Ubuntu "Untrusted application" popup!), and Bash completion.
  - Built `.desktop` bundles now have `0755` permissions.
- **Guided Progressive-Disclosure UX (`gui.py`, `i18n.py`, `cli.py`):**
  - Added a clear **"What To Do"** guide card at the top of the GUI (`EN` / `RU` / `HY`), ONE clear primary action button with a plain safety hint underneath, and collapsed advanced actions (`Check only`, `Install to menu`, `Restore`, `Uninstall`) inside **More options** — eliminating initial button clutter.
  - Added a plain 1-line guide banner to the interactive terminal menu.

## [0.5.0] - 2026-12-19

### Changed
- **General Open-Source Project Rename (`armath-repo-guard` → `apt-repo-guard`):**
  - Renamed CLI command, Python package, desktop entry, drop-in config names (`99-apt-repo-guard-no-autoupdate`, `99-apt-repo-guard-tuning`, `99-apt-repo-guard-disable-offline-update.{pkla,rules}`), backup path (`/var/backups/apt-repo-guard`), and single-file release deliverables (`dist/v0.5.0/apt-repo-guard-v0.5.0.sh` & `dist/v0.5.0/APT-Repo-Guard-v0.5.0.desktop`) to general-purpose names for any Ubuntu, Debian, or Raspberry Pi system.

## [0.4.0] - 2026-12-19

### Added
- **Trilingual Double-Click `.desktop` GUI App (`i18n.py`, `gui.py`, `scripts/build.py`):**
  - `scripts/build.py` now outputs both `dist/v0.4.0/armath-repo-guard-v0.4.0.sh` (CLI) and `dist/v0.4.0/Armath-Repo-Guard-v0.4.0.desktop` (single-file double-click GUI app, Raspbian 10 `pcmanfm` BFS-compatible, SHA-256 verified in-memory loader).
  - Full **English (default), Russian (`RU`), and Armenian (`HY`)** support in both FreeDesktop `.desktop` metadata (`Name[ru]`, `Name[hy]`, `Comment[ru]`, `Comment[hy]`) and a 1-click live `EN | RU | HY` switcher in the GUI header (remembers selection in `~/.config/armath-repo-guard/ui-lang`, defaults to `en`).
  - Native GTK3 GUI with automatic Tkinter fallback, passwordless `sudo -n` checked before `pkexec`, background worker execution, and collapsible Technical Details log.
  - `install-cli` now also installs the trilingual Applications Menu entry `/usr/local/share/applications/armath-repo-guard.desktop` (cleanly removed by `uninstall` + `update-desktop-database`).
- **`git`-Standard, Automation-First English CLI (`cli.py`, `tui.py`):**
  - Added `help [command]`, `gui [--lang en|ru|hy]`, standard `-n` short alias for `--dry-run`, global flags working before OR after subcommands (`shared_root` / `shared_sub`), and concise `git`-style `Did you mean:` suggestions on command typos (exit `2`).

## [0.3.1] - 2026-12-19

### Improved (Adopted Best Practices From `https-time-sync`)
- **Looping Interactive Menu With Live Status & Smart Default (`tui.py`, `cli.py`):** The interactive menu now stays open in a clean loop with `"Press Enter to return to the menu..."` and `[0] Exit`, refreshes live installed version & baseline status on every turn, and auto-selects the smartest default action (`install-cli` when running from an uninstalled/newer bundle, `diagnose` once up to date).
- **Automatic `sudo` Elevation Inside Menu (`cli.py`):** Coaches can now open `bash armath-repo-guard-v0.3.1.sh` without `sudo`; read-only actions (`diagnose`, `autoupdate status`, `completion`) run unprivileged while privileged actions (`apply`, `restore`, `uninstall`, `install-cli`) automatically elevate via `sudo`.
- **Clean Systemd Restore (`backup.py`):** Runs `systemctl daemon-reload` and `systemctl reset-failed` after restoring timers/services on live Linux so no failed unit ghosts remain.

## [0.3.0] - 2026-12-19

### Added
- **Single-File Release Distribution (`scripts/build.py`, `selfinstall.py`, `cli.py`, `install.sh`):**
  - Added pure Python 3.6+ stdlib build script (`python3 scripts/build.py`) that compiles the modular `src/armath_repo_guard/` tree into **ONE** versioned, reproducible, pure-ASCII, pure-LF file: `dist/v<VERSION>/armath-repo-guard-v<VERSION>.sh` (~48 KB).
  - Polyglot `sh`/`bash`/`python3`/`./` header works directly from FAT32/exFAT USB drives without `chmod +x`, tolerates Windows CRLF damage, verifies its embedded zlib payload with SHA-256 before executing, and imports all modules straight from memory via a PEP 451 `sys.meta_path` loader (zero temp files, zero SD-card writes, zero `__pycache__`).
  - Added `install-cli [--dry-run] [--yes]` subcommand (and interactive menu option when running from an uninstalled bundle) to install that single file atomically to `/usr/local/bin/armath-repo-guard` + `/etc/bash_completion.d/armath-repo-guard`, automatically migrate legacy `/opt/armath-repo-guard` installs, skip no-op reinstalls (`UP-TO-DATE`), and guard against accidental downgrades.
  - Updated `install.sh` to build the single-file release and install it via `install-cli`, so there is only one installed layout (`/usr/local/bin/armath-repo-guard`, zero `/opt` folder needed).
  - Added `tests/test_single_file_release.py` verifying reproducible builds, in-memory execution, CRLF resilience, SHA-256 tamper rejection, legacy migration, downgrade protection, and zero-leftover self-uninstall.

### Fixed
- **Non-Root `diagnose` APT Lock False Positive (`locks.py`):** Distinguished `EACCES`/`EPERM` on `os.open()` from real `flock` contention (`EAGAIN`/`EWOULDBLOCK`) so running read-only `diagnose` without `sudo` no longer falsely reports all 4 dpkg/APT lock files as `BUSY`.

## [0.2.0] - 2026-12-19

### Added
- **Best-Practice Terminal UI/UX (`tui.py`, `cli.py`, `install.sh`):**
  - **Dual-Mode Terminal Experience:** Running `sudo armath-repo-guard` with no arguments on an interactive TTY opens a clean numbered guided menu; running with flags/pipes stays 100% deterministic and scriptable.
  - **`NO_COLOR` & `LC_ALL=C` Adaptive Styling:** Honors `NO_COLOR`, `TERM=dumb`, `--no-color`, `--color={auto,always,never}`, and degrades gracefully from UTF-8 checkmarks/arrows to pure ASCII on minimal SSH locales.
  - **Live Progress + Before → After Diff Preview & `[Y/n]` Confirmation:** Shows inline `[1/N]` probe progress on `stderr`, color-coded Before → After diffs before touching `/etc/apt`, and prompts `[Y/n]` interactively (skippable with `-y`/`--yes`).
  - **Machine-Readable `--json`, Actionable Error Cards & Standard Exit Codes (`0/1/2/3/4/130`):** Structured JSON output on `diagnose`, `autoupdate status`, and `restore --list`; clean `Ctrl+C` (exit `130`) and `BrokenPipeError` handling; `Problem / Why / Fix` error hints.
  - **Bash Tab-Completion (`completion bash`):** Installed to `/etc/bash_completion.d/armath-repo-guard` by `install.sh` and removed cleanly by `uninstall`.

## [0.1.3] - 2026-12-18

### Fixed
- **Zero Leftovers on `restore` & New Complete `uninstall` (`backup.py`, `cli.py`, `uninstall.sh`):**
  - `restore` now removes compiled `/etc/dconf/db/local` (when empty), runs `dconf update`, always unmasks `packagekit-offline-update.service`, and prunes empty directories left by removed drop-ins.
  - Added `armath-repo-guard uninstall [--purge-backups]` and `sudo ./uninstall.sh` to restore active baseline and cleanly remove `/opt/armath-repo-guard` and `/usr/local/bin/armath-repo-guard`.

## [0.1.2] - 2026-12-18

### Fixed
- **Twice-Installation Immutable Baseline Protection (`backup.py`, `cli.py`):**
  - First successful `apply` seals an immutable read-only **`baseline`** snapshot (`/var/backups/armath-repo-guard/baseline/`) of the true original pre-install system (and also archives any pre-existing manual `/etc/apt/*.bak` files).
  - Running `apply` a 2nd, 3rd, or 10th time NEVER overwrites `baseline`, skips creating duplicate backups when already converged (`already_converged: True`), and defaults `sudo armath-repo-guard restore` to **`baseline`** (archiving restored baselines under `restored-baseline-<timestamp>` so zero backups are ever deleted!).

## [0.1.1] - 2026-12-18

### Changed
- **Ubuntu-Only Auto-Update Default:** `apply` and `autoupdate off` now disable auto-updates **only on Ubuntu** by default (leaving Raspbian/Debian untouched unless `--autoupdate-all-distros` / `--force` is explicitly passed).
- **Complete Ubuntu Shutdown-Update Loop & Hang Elimination (`autoupdate.py`):**
  - Adds `Unattended-Upgrade::InstallOnShutdown "false";` alongside `APT::Periodic::* "0";`.
  - Clears stuck PackageKit offline shutdown triggers (`/system-update`, `/var/lib/PackageKit/prepared-update`, `offline-update-action`) that repeatedly attempt and fail updates on shutdown.
  - Blocks GNOME's *"Install pending software updates"* shutdown checkbox via Polkit `.pkla` (Ubuntu 18.04–22.04 Polkit `0.105`) AND `.rules` (Ubuntu 24.04+ Polkit `123+`), masks `packagekit-offline-update.service`, and disables GNOME Software background update staging via system-wide `dconf` (`download-updates=false`).
  - Fully backed up and reversible via `restore` and `autoupdate on`.

## [0.1.0] - 2026-12-18

### Added
- **Standalone Zero-Dependency Package (`apps/armath-repo-guard`):** Pure Python 3.6+ stdlib (verified compatible with stock Ubuntu `18.04` Python `3.6.9` and Raspbian `10` Python `3.7.3`) with pure Unix `LF` line endings and 1-word `./armath-repo-guard` launcher (no `PYTHONPATH`, `venv`, or `pip` needed).
- **Read-Only Diagnostics (`diagnose`):** Inspects `/etc/os-release`, `dpkg` primary & foreign architectures, system clock sanity, active dpkg/APT locks, installed browser versions, live HTTP `InRelease`/`Release` status for every configured repository, and plain-English `apt-get update` error classification (`archive.canonical.com`, `armv7l`, `NO_PUBKEY`/`EXPKEYSIG`, clock skew, `404`, suite changes, dpkg locks).
- **Offline-Safe Live-Probed Mirror Repair (`fix-repos` / `apply`):**
  - Keeps healthy HTTP `200` mirrors untouched (protecting live `archive.ubuntu.com bionic` and `archive.raspberrypi.org buster`).
  - Refuses to modify any file when offline.
  - Migrates HTTP `404` official distro mirrors (`raspbian.raspberrypi.org` → `legacy.raspbian.org`, `archive.ubuntu.com`/`security.ubuntu.com`/`ports.ubuntu.com` → `old-releases.ubuntu.com`, `deb.debian.org` → `archive.debian.org`) ONLY after verifying HTTP `200` + matching `Codename`/`Architectures` metadata on the target archive.
  - Safely comments out unreachable retired `archive.canonical.com` Partner lines once primary mirror health is confirmed.
  - Zero-risk `armv7l` foreign-arch handling (removes `armv7l` only if `0` packages use it; otherwise pins `[arch=armhf]` on repo lines).
  - Writes conservative APT IPv4/timeout tuning (`99-armath-apt-tuning`).
- **Reversible Auto-Update Shutdown (`autoupdate off|on|status`):** Disables `APT::Periodic`, `apt-daily.timer`, `apt-daily-upgrade.timer`, `unattended-upgrades.service`, and Ubuntu `Prompt=never` without ever running `apt upgrade` or touching legacy browsers.
- **Transactional SHA-256 Backups, Automatic Rollback & 1-Command Restore (`restore`):** Backs up all touched files before writing, runs post-apply `apt-get update --allow-releaseinfo-change`, and automatically rolls back if verification fails.

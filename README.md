# Armath Repo Guard (`armath-repo-guard`)

Standalone Linux utility for **Ubuntu** (`18.04 bionic` and newer/older releases) and **Raspberry Pi / Raspbian / Debian** (`10 buster` and newer/older releases).

- **Single-File Release (`v0.3.1`, like `https-time-sync`):** Copy **ONE** self-contained file (`armath-repo-guard-v0.3.1.sh`, ~49 KB, pure ASCII, pure LF) via USB or `scp` and run it directly with `bash`, `sh`, `python3`, or `./` — works on FAT32/exFAT USB drives without `chmod +x`, imports straight from memory (zero temp files, zero SD wear, SHA-256 verified), and installs itself as `/usr/local/bin/armath-repo-guard` with `install-cli`.
- **Zero dependencies & zero `PYTHONPATH`:** Uses only Python 3.6+ standard library (`Ubuntu 18.04` ships Python `3.6.9`; `Raspbian 10` ships Python `3.7.3`) — works even when `apt` is currently broken!
- **Best-practice Terminal UX:** Run `bash armath-repo-guard-v0.3.1.sh` (even **without `sudo`**!) for a looping interactive menu that shows live installed status, picks the smart default action, and auto-elevates with `sudo` only for privileged commands — or script any subcommand cleanly with `--json`, `--yes` (`-y`), `-q`/`-v`, `--no-color` / `NO_COLOR`, automatic ASCII fallback, live HTTP probe progress, Before→After diff preview, Problem/Why/Fix error boxes, semantic exit codes (`0/1/2/3/4/130`), and `bash` tab completion.
- **Never guesses:** Probes every repository URL live over HTTP/HTTPS before touching a single line, and refuses to modify anything if the computer is offline.
- **High-safety immutable baseline & rollback:** The very first `apply` seals an **immutable `baseline`** backup (never overwritten or shadowed even if you run `apply` or `install-cli` 2, 3, or 10 times!), runs `apt-get update` afterward to verify health, **automatically rolls back** on errors, and makes `sudo armath-repo-guard restore` return the true original pre-install state without ever deleting backups.
- **Stops Ubuntu's stuck shutdown updates (Ubuntu-only by default):** Eliminates Ubuntu's repeating *"Install pending software updates"* / `unattended-upgrade-shutdown` shutdown loop (clears stuck `/system-update` & PackageKit staged markers, sets `InstallOnShutdown "false"`, hides the GNOME shutdown update checkbox via Polkit, disables GNOME Software background downloads, and turns off `apt-daily`/`unattended-upgrades` timers). Leaves Raspbian/Debian auto-updates untouched by default, never runs `apt upgrade`, and never modifies `Chromium 78` or `Google Chrome 77`.

---

## Quick Start (Single-File Release — Recommended)

### 1. Copy ONE file to Ubuntu PC (`armath-pc`) or Raspberry Pi (`armathpi`)
Build once (or grab from `dist/v0.3.1/`):
```bash
python3 scripts/build.py
```
Copy the single file via `scp` or USB flash drive:
```powershell
scp apps\armath-repo-guard\dist\v0.3.1\armath-repo-guard-v0.3.1.sh armath@192.168.1.52:~/
scp apps\armath-repo-guard\dist\v0.3.1\armath-repo-guard-v0.3.1.sh pi@192.168.1.100:~/
```

### 2. Run directly (no `chmod +x`, no install, and no `sudo` needed to open the menu!)
```bash
bash armath-repo-guard-v0.3.1.sh                                   # Looping interactive menu (auto-sudo when needed)
bash armath-repo-guard-v0.3.1.sh diagnose --check-apt-output       # Read-only check (0 files changed)
sudo bash armath-repo-guard-v0.3.1.sh apply                        # Preview diff -> confirm [Y/n] -> apply
sudo bash armath-repo-guard-v0.3.1.sh apply --yes                  # Unattended / scripted mode
```

### 3. Optional: Install as the system-wide `armath-repo-guard` command (+ Bash completion)
```bash
sudo bash armath-repo-guard-v0.3.1.sh install-cli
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

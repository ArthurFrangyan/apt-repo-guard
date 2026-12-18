# Armath Repo Guard (`armath-repo-guard`)

Standalone Linux utility for **Ubuntu** (`18.04 bionic` and newer/older releases) and **Raspberry Pi / Raspbian / Debian** (`10 buster` and newer/older releases).

- **Zero dependencies & zero `PYTHONPATH`:** Uses only Python 3.6+ standard library (`Ubuntu 18.04` ships Python `3.6.9`; `Raspbian 10` ships Python `3.7.3`) — works even when `apt` is currently broken!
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

### 2. Inspect safely first (100% read-only — modifies ZERO files!)
```bash
cd ~/armath-repo-guard
chmod +x armath-repo-guard install.sh
sudo ./armath-repo-guard diagnose --check-apt-output
```

### 3. Apply verified fixes + turn off auto-updates (with automatic backup & rollback)
```bash
sudo ./armath-repo-guard apply
```

### 4. Optional: Install system-wide command (`armath-repo-guard`)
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
| `diagnose [--check-apt-output]` | Shows OS, arch, foreign archs, clock sanity, dpkg locks, live HTTP probe of every repo line, and plain-English explanation of `apt-get update` messages | **No** (read-only) |
| `apply [--dry-run] [--disable-dead-ppas]` | Backs up `/etc/apt/`, fixes only verified broken mirrors, removes unused bogus `armv7l` arch (or pins `[arch=armhf]`), tunes IPv4/timeouts, disables auto-updates, verifies `apt-get update` (auto-rolls back on error) | Yes (unless `--dry-run`) |
| `fix-repos [--dry-run]` | Same safe mirror repair & verification without changing auto-update settings | Yes (unless `--dry-run`) |
| `autoupdate {off\|on\|status}` | Turns background auto-updates off, back on, or shows status | Only for `off`/`on` |
| `protect [--hold PKG ...]` | Prints installed browser versions; optionally freezes (`apt-mark hold`) specific packages (**OFF by default**) | Only if `--hold`/`--unhold` passed |
| `restore [--list\|BACKUP_ID]` | Restores exact SHA-256 verified original baseline files, `dconf`, and systemd timer states | Yes |
| `uninstall [--purge-backups]` | Restores active baseline and removes `/opt/armath-repo-guard` & `/usr/local/bin/armath-repo-guard` (also `sudo ./uninstall.sh`) | Yes |

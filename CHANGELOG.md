# Changelog

All notable changes to **Armath Repo Guard (`armath-repo-guard`)** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project follows [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html).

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

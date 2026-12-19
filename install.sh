#!/usr/bin/env bash
# Install apt-repo-guard from the source tree.
# Builds the single-file release (scripts/build.py) and installs that ONE file as
# /usr/local/bin/apt-repo-guard (+ bash completion). Re-running is safe; the old
# /opt/apt-repo-guard layout from v0.1/v0.2 is migrated automatically.
set -euo pipefail

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  echo "Please run with sudo: sudo ./install.sh" >&2
  exit 1
fi
if ! command -v python3 >/dev/null 2>&1; then
  echo "ERROR: python3 is required (Ubuntu 18.04 / Raspbian 10 ship it by default)." >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VERSION="$(tr -d '[:space:]' < "$SCRIPT_DIR/VERSION")"
WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT

python3 -B "$SCRIPT_DIR/scripts/build.py" --out-dir "$WORK_DIR" --cli-only --quiet
python3 -B "$WORK_DIR/v$VERSION/apt-repo-guard-v$VERSION.sh" install-cli --yes "$@"

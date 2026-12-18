#!/usr/bin/env bash
set -euo pipefail

if [ "${EUID:-$(id -u)}" -ne 0 ]; then
  echo "Please run with sudo: sudo ./install.sh" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INSTALL_DIR="/opt/armath-repo-guard"
BIN_LINK="/usr/local/bin/armath-repo-guard"

mkdir -p "$INSTALL_DIR"
rm -rf "$INSTALL_DIR/src"
cp -a "$SCRIPT_DIR/VERSION" "$SCRIPT_DIR/armath-repo-guard" "$SCRIPT_DIR/README.md" "$SCRIPT_DIR/CHANGELOG.md" "$INSTALL_DIR/"
cp -a "$SCRIPT_DIR/src" "$INSTALL_DIR/src"
chmod 755 "$INSTALL_DIR/armath-repo-guard"
ln -sf "$INSTALL_DIR/armath-repo-guard" "$BIN_LINK"

if [ -d /etc/bash_completion.d ]; then
  "$BIN_LINK" completion bash > /etc/bash_completion.d/armath-repo-guard
  chmod 644 /etc/bash_completion.d/armath-repo-guard
fi

echo "Installed armath-repo-guard ($(cat "$INSTALL_DIR/VERSION")) to $BIN_LINK"
echo "Interactive menu: sudo armath-repo-guard"
echo "Read-only check : sudo armath-repo-guard diagnose --check-apt-output"

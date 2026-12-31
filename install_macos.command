#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

echo "======================================================="
echo "  OpenScope-2C53T PC-Link Cockpit - macOS Installer"
echo "======================================================="
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 not found! Install via Homebrew (brew install python) or https://www.python.org/downloads/"
  exit 1
fi

echo "[1/2] Creating virtual environment (.venv)..."
python3 -m venv .venv

echo "[2/2] Installing dependencies..."
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/pip install -e .

chmod +x start_macos.command flash_macos.command

echo ""
echo "[OK] Installation complete!"
echo "Double-click start_macos.command to launch OpenScope-2C53T PC-Link."
echo "Tip: Run './start_macos.command --lan' to view on a tablet/phone over WiFi."

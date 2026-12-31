#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
  echo "Please run install_macos.command first!"
  exit 1
fi

.venv/bin/python tools/flash_firmware.py "$@"

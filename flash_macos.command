#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ $# -lt 1 ]]; then
  echo "Usage: ./flash_macos.command path/to/openscope-2c53t-ownfpga-meter-pclink.bin"
  exit 1
fi

.venv/bin/python tools/flash_firmware.py "$@"

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x ".venv/bin/python" ]]; then
  ./install_linux.sh
fi

PORT="${OPENSCOPE_PORT:-8765}"
URL="http://127.0.0.1:${PORT}"

if ! curl -fsS "${URL}/api/meta" >/dev/null 2>&1; then
  .venv/bin/python -m openscope_pclink.server --port "$PORT" "$@" >/tmp/openscope-pclink.log 2>&1 &
  for _ in $(seq 1 30); do
    if curl -fsS "${URL}/api/meta" >/dev/null 2>&1; then
      break
    fi
    sleep 0.15
  done
fi

if command -v google-chrome >/dev/null 2>&1; then
  exec google-chrome --app="$URL"
elif command -v chromium >/dev/null 2>&1; then
  exec chromium --app="$URL"
elif command -v chromium-browser >/dev/null 2>&1; then
  exec chromium-browser --app="$URL"
else
  exec xdg-open "$URL"
fi

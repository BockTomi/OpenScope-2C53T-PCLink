#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
ROOT_DIR="$(pwd)"

echo "======================================================="
echo "  OpenScope-2C53T PC-Link Cockpit - Linux Installer"
echo "======================================================="
echo ""

if ! command -v python3 >/dev/null 2>&1; then
  echo "[ERROR] python3 not found! Install with: sudo apt install python3 python3-venv"
  exit 1
fi

echo "[1/3] Creating virtual environment (.venv)..."
python3 -m venv .venv

echo "[2/3] Installing dependencies..."
.venv/bin/python -m pip install --upgrade pip --quiet
.venv/bin/pip install -e .

chmod +x start_linux.sh flash_linux.sh

echo "[3/3] Installing desktop application launcher..."
mkdir -p "$HOME/.local/share/applications"
cat > "$HOME/.local/share/applications/openscope-pclink.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=OpenScope-2C53T PC-Link
Comment=Oscilloscope, Multimeter, Signal Generator & Amp Bench Cockpit for FNIRSI 2C53T
Exec=${ROOT_DIR}/start_linux.sh
Icon=utilities-system-monitor
Terminal=false
Categories=Development;Electronics;Science;Engineering;
Keywords=oscilloscope;fnirsi;2c53t;openscope;multimeter;can;
EOF

if ! id -nG "$USER" | grep -qwE "dialout|uucp"; then
  echo ""
  echo "[NOTE] Your user ($USER) is not in the 'dialout' group yet."
  echo "       For USB serial access without sudo, run:"
  echo "         sudo usermod -aG dialout $USER"
  echo "       and log out / back in."
fi

echo ""
echo "[OK] Installation complete!"
echo "Launch from your application menu (OpenScope-2C53T PC-Link) or run: ./start_linux.sh"
echo "Tip: Run './start_linux.sh --lan' to view on a tablet/phone over WiFi."

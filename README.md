<p align="center">
  <strong>🇬🇧 English</strong> &nbsp;|&nbsp; <a href="README.hu.md">🇭🇺 Magyar</a>
</p>

# OpenScope-2C53T PC-Link Cockpit

A cross-platform (**Windows, macOS, Linux**) benchtop cockpit, unified firmware extension, protocol analyzer, and amplifier benchmark suite for the **FNIRSI 2C53T** running [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T).

> **Highlights:** Turns the handheld FNIRSI 2C53T into a live **simultaneous 3-in-1 bench instrument** over USB-C — running the **2-channel Oscilloscope**, **galvanically isolated 12-function Multimeter**, and **Signal Generator** at the exact same time, with a 60 FPS Cockpit UI (runtime **HU ⇄ EN** language switch) and optional WiFi/LAN tablet viewing.

---

## Features

### 1. Unified Custom Firmware (`firmware_patch/`)
- **Open-Source FPGA (`ownfpga`) + Full 12-Function Multimeter** combined in one build (`Peak Detect`, `Average`, hardware edge trigger, wide horizontal trigger position, fast re-arm).
- **Simultaneous Scope + Isolated DMM (`ESP_KEY_DUAL_DMM`):** Toggleable from the device menu (`Settings → Oscilloscope → Dual DMM`) or PC-Link. Keeps `PC11` + `USART2` alive in Scope mode **without touching CH1/CH2 scope relays**, and shows a live compact DMM readout pill on the 2C53T LCD.
- **Simultaneous Remote Signal Generator (`ESP_KEY_SG_*`):** Drives `DAC2/PA5` + `TMR7` + `DMA2` independently while Scope & DMM run live.
- **Factory 0 V Zero-Point Export (`ESP_KEY_CH_ZERO`):** Accurate absolute DC voltage readout on PC.

### 2. PC-Link Cockpit Dashboard (`openscope_pclink/`)
- **60 FPS Canvas Oscilloscope:** Draggable `CH1`/`CH2` vertical ground handles (double-click to center, `Center` & `Split ±2` buttons), per-channel independent `X 1×–16×` horizontal zoom, mouse-wheel Timebase zoom, exact hardware-mapped draggable Trigger Level + `0 V` / `50%` buttons, `Δt / 1/Δt / ΔV` cursors, and PNG screenshot export.
- **Always-Visible Live Multimeter Card:** Big digits, `HOLD` / `REL` / `RST`, live mini trend chart, and 1-click fullscreen DMM modal.
- **Math & Live FFT Spectrum:** `CH1 − CH2` (differential / BTL), `CH1 + CH2`, `CH1 × CH2`, Hann/Hamming/Blackman/Rect FFT in dBV with peak frequency and coarse THD%.
- **5 Software Protocol Decoders:** **CAN 2.0A/B** (125k–1M, bit-destuffing + CRC-15), **LIN 1.3/2.x** (Break/Sync/PID/Checksum), **UART**, **I2C**, and **SPI**.
- **Synchronized Session Recording & Offline Replay:** Records synced Scope frames + DMM time series to disk with timeline scrubbing and **CSV / NPZ / DMM CSV** export.
- **Bilingual UI:** Switch between **Hungarian** and **English** at runtime with one click (`HU ⇄ EN`).

### 3. Amplifier Benchmark Suite (Normal & Bridged / BTL)
- **Automated 20 Hz – 20 kHz Bode Sweep** with automatic timebase switching, log-frequency plot, `-3 dB` low/high cutoff detection, and `±dB` flatness.
- **Live & Automated Ramp RMS Power + Clipping Meter** (`8 Ω / 4 Ω / 2 Ω / 1 Ω`, `1%` & `10%` THD limits) supporting both **Normal / Single-Ended (`CH1`/`CH2`)** and **Bridged / BTL (`CH1 − CH2`)** modes with built-in GND safety guidance.
- **Real Efficiency (`η = P_out / P_in`) & Heat Loss** using the galvanically isolated SD7502 multimeter (`Shunt mV`, `Direct A`, `V_DC`, or manual current).
- **Output DC Offset (`mV`)** & **1 kHz Square Slew Rate (`V/µs`) / Rise Time / Overshoot**.
- **1-Click Printable HTML/SVG + JSON Benchmark Report.**

---

## Installation (Windows, macOS, Linux)

Requires **Python 3.10+**. No second repository clone is needed — the OpenScope wire-protocol client (`openscope/`) is bundled cleanly under GPL-3.0.

### Windows (10 / 11)
1. Install [Python 3.10+](https://www.python.org/downloads/) (check **"Add Python to PATH"**).
2. Download or clone this repository.
3. Double-click **`install_windows.bat`** — creates `.venv`, installs dependencies, and creates a Desktop shortcut (**OpenScope-2C53T PC-Link**).
4. Launch via Desktop shortcut or **`start_windows.bat`** (or `start_windows.bat --lan` for WiFi/tablet access, `--demo` without hardware).
5. *(USB Driver note)*: Windows 10/11 automatically loads `usbser.sys` for the Artery AT32 Virtual COM Port (`VID:2E3C PID:5740`).

### macOS (Apple Silicon & Intel)
1. Ensure Python 3.10+ is installed (`brew install python` or python.org).
2. Open Terminal once in the repo folder to allow execution (if downloaded as ZIP):
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Double-click **`install_macos.command`**, then **`start_macos.command`** (or `./start_macos.command --lan`).

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- If prompted, add yourself to the `dialout` group once (`sudo usermod -aG dialout $USER` and re-login) for rootless USB access.
- Launch from your application menu (**OpenScope-2C53T PC-Link**) or run `./start_linux.sh` (`--lan` for WiFi/tablet viewing, `--demo` without hardware).

---

## Flashing the Firmware (USB-C, No IAP Mode Required)

> **Always back up your 4 KB factory calibration page (`0x08006000`) first** using OpenScope's `caldump` before modifying your device!

Once your 2C53T is running OpenScope (v0.5+ with `fwload`), the prebuilt binaries are already included in [`firmware_bin/`](firmware_bin/) — flash over USB-C in one click:
- **Windows:** double-click **`flash_windows.bat`** (defaults to `ownfpga-meter-pclink.bin`, or drag & drop another `.bin` / pass `coldtrace`)
- **macOS:** double-click **`flash_macos.command`** (or `./flash_macos.command coldtrace`)
- **Linux:** `./flash_linux.sh` (or `./flash_linux.sh coldtrace`)

When switching from a **stock-bitstream** build to **`ownfpga`** for the first time, perform **one full power-off cycle** (unplug USB, hold POWER until off, wait 3 s, plug back in) so the GW1N-2 FPGA SRAM clears.

To compile the firmware yourself from source, see [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

---

## Electrical Safety
- The **Multimeter (SD7502)** is galvanically isolated (`π122U31`).
- **CH1 / CH2 BNC GND, GEN GND, and USB-C GND are tied together!** When measuring grounded devices or bridged (BTL) amplifiers:
  - Run your laptop **on battery** or use a **USB isolator**.
  - For **Bridged (BTL) amplifiers**, NEVER clip probe GND to speaker `(-)`. Clip probe GND to supply/common GND, `CH1 → SPK+`, `CH2 → SPK−`, and select **Bridged / BTL (`CH1 − CH2`)** mode.

## License & Credits
- Licensed under **GPL-3.0-or-later** ([`LICENSE`](LICENSE)).
- Built on top of [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) and its `openscope_host` wire protocol & `cdc_flash.py` utility.

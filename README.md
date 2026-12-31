<p align="center">
  <strong>🇬🇧 English</strong> &nbsp;|&nbsp; <a href="README.hu.md">🇭🇺 Magyar</a>
</p>

<h1 align="center">OpenScope-2C53T PC-Link Cockpit</h1>

<p align="center">
  <strong>Turn the pocket-sized FNIRSI 2C53T into a live, simultaneous 3-in-1 benchtop instrument on your PC.</strong>
</p>

<p align="center">
  <a href="https://github.com/BockTomi/OpenScope-2C53T-PCLink/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/BockTomi/OpenScope-2C53T-PCLink/ci.yml?branch=main&label=CI&style=flat-square" alt="CI status"></a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-38bdf8?style=flat-square" alt="Platforms">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776ab?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+">
  <img src="https://img.shields.io/badge/UI-EN%20%E2%87%84%20HU-22c55e?style=flat-square" alt="Bilingual UI">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-GPL--3.0-f59e0b?style=flat-square" alt="GPL-3.0"></a>
</p>

<p align="center">
  <b><a href="#quick-start-windows-macos-linux">Install</a></b> ·
  <b><a href="#what-it-can-do">What it does</a></b> ·
  <b><a href="#probe-calibration--amplifier-benchmark">Probe Cal &amp; Amp Bench</a></b> ·
  <b><a href="#flashing-the-firmware">Firmware Flash</a></b> ·
  <b><a href="#electrical-safety">Safety</a></b> ·
  <b><a href="firmware_patch/BUILD.md">Build from source</a></b>
</p>

<p align="center">
  <img src="docs/images/cockpit-main-en.png" alt="OpenScope-2C53T PC-Link Cockpit — live 2-channel oscilloscope, isolated multimeter, FFT spectrum, and signal generator running simultaneously" width="100%">
</p>

---

## Why this project exists

The **FNIRSI 2C53T** is a remarkably capable little 3-in-1 handheld, and [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) already gave it a huge upgrade with proper triggering, open FPGA work, and clean menus.

Still, on a real workbench you quickly miss a few things that desktop instruments take for granted:
- **On stock USB**, you can only pull static screenshots — no live waveforms, no PC control, no long recordings.
- **You had to pick one tool at a time** — either the oscilloscope *or* the multimeter *or* the signal generator.
- **No built-in probe compensation assistant**, no protocol decoders, and no easy way to run an automated **amplifier Bode sweep & RMS power test**.

**OpenScope-2C53T PC-Link Cockpit** fixes all of that. Plug in a single USB-C cable and your 2C53T becomes a **real simultaneous 3-in-1 benchtop workstation**: live 2-channel oscilloscope, galvanically isolated 12-function multimeter, and signal generator — all running at the same time on a clean 60 FPS dashboard (with instant **EN ⇄ HU** switching and optional WiFi viewing on a phone or tablet).

> [!WARNING]
> **For the FNIRSI 2C53T only.** Never flash these binaries to a 2C23T, 2C53P, or any other model.
>
> **Back up your 4 KB factory calibration (`0x08006000`) first** using OpenScope's `caldump` before modifying a stock device — it is unique to your unit and cannot be recreated once overwritten.

---

## What it can do

### Unified custom firmware (prebuilt `.bin` included in [`firmware_bin/`](firmware_bin/))
- **Open-source FPGA (`ownfpga`) + full 12-function multimeter** in a single build — you get `Peak Detect`, `Average`, hardware edge triggering, wide horizontal trigger positioning, and fast re-arm without giving up any multimeter range.
- **Simultaneous Scope + Isolated DMM:** Toggleable directly from the 2C53T (`Settings → Oscilloscope → Dual DMM`) or from the PC top bar. Keeps the isolated `SD7502` multimeter alive over `USART2` while the oscilloscope runs — without disturbing CH1/CH2 relays — and even shows a compact live DMM readout on the handheld LCD.
- **Simultaneous Signal Generator (`GEN`):** Control waveform, frequency, amplitude, and duty cycle over USB while watching the result live on CH1/CH2.
- **True 0 V calibration export:** Sends the factory zero-point per channel so DC measurements on PC stay accurate.

### Live PC-Link Cockpit (`openscope_pclink/`)
- **60 FPS Oscilloscope:** Drag CH1/CH2 ground arrows directly on the left edge (double-click to center, or use `Center` / `Split ±2`), independent per-channel `X 1×–16×` zoom, mouse-wheel Timebase zoom, smooth hardware-mapped Trigger Level dragging + `0 V` / `50%` shortcuts, `Δt / 1/Δt / ΔV` cursors, Math (`CH1 − CH2`, `CH1 + CH2`, `CH1 × CH2`), and live FFT spectrum (dBV + peak frequency + coarse THD%).
- **Always-Visible Multimeter Card:** Big readable digits, `HOLD` / `REL` / `RST`, live mini trend graph, and a 1-click fullscreen view.
- **5 Software Protocol Decoders:** **CAN 2.0A/B** (125k–1M with bit-destuffing & CRC-15), **LIN 1.3/2.x**, **UART**, **I2C**, and **SPI**.
- **Session Recording & Offline Replay:** Record synchronized oscilloscope frames and multimeter readings to disk, scrub through the timeline later, or export to **CSV / NPZ / PNG**.
- **1-Click WiFi / LAN Sharing (`📶 WiFi`):** Toggle network sharing directly from the top bar whenever you want to view or control the instrument from a phone or tablet on the same WiFi (click the displayed `http://192.168.x.x:8765` pill to copy). When turned off, the LAN port is closed immediately.
- **Try without hardware:** Run with `--demo` to explore every screen right away.

---

## Probe Calibration & Amplifier Benchmark

| 1-Click Probe Calibration (`Probe Cal`) | Amplifier Benchmark (`Amp Benchmark`) |
|---|---|
| ![Live Probe Calibration with zoomed corner overlay and compensation guide](docs/images/cockpit-probe-cal.png) | ![Amplifier Benchmark with 20 Hz to 20 kHz Bode sweep, RMS power, DC offset, and slew rate](docs/images/cockpit-amp-bench.png) |
| Uses the built-in **1 kHz / 3.0 Vpp** square wave (`GEN`) to guide 10× probe trimmer adjustment in real time: live zoomed corner overlay against an ideal square wave, **Under / Optimal / Over** visual guide, automatic **1× / 10× switch mismatch detection**, 0 V offset check, and 1-click restore on exit. | Measures **any audio amplifier** — both **Normal / Single-Ended (`CH1`/`CH2`)** and **Bridged / BTL (`CH1 − CH2`)** — with an automated **20 Hz – 20 kHz Bode sweep** (`-3 dB` cutoffs & flatness), live/ramp **RMS power** (`8 / 4 / 2 / 1 Ω`) with `1% / 10%` clipping detection, efficiency (`η %`) via the isolated DMM, output DC offset, 1 kHz slew rate, and a **1-click printable HTML/SVG report**. |

---

## Quick Start (Windows, macOS, Linux)

All you need is **Python 3.10+**. The GPL-3.0 OpenScope wire-protocol layer (`openscope/`) is already bundled — no second clone needed.

### Windows (10 / 11)
1. Install [Python 3.10+](https://www.python.org/downloads/) — make sure to check **"Add Python to PATH"**.
2. Clone or download this repository as a ZIP and unzip it.
3. Double-click **`install_windows.bat`** — sets up `.venv`, installs packages, and puts an **OpenScope-2C53T PC-Link** shortcut on your Desktop.
4. Start it from the Desktop shortcut or **`start_windows.bat`** *(pass `--lan` for WiFi/tablet access or `--demo` without hardware)*.

> [!TIP]
> Windows 10 and 11 automatically load `usbser.sys` for the Artery AT32 Virtual COM Port (`VID:2E3C PID:5740`) — no third-party USB driver needed.

### macOS (Apple Silicon & Intel)
1. Make sure Python 3.10+ is installed (`brew install python` or python.org).
2. If downloaded as a ZIP, open Terminal in the folder once to make the scripts executable:
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Double-click **`install_macos.command`**, then launch with **`start_macos.command`** *(or `./start_macos.command --lan`)*.

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- If prompted, add yourself to `dialout` once (`sudo usermod -aG dialout $USER`, then log out and back in) for rootless USB access.
- Launch from your app menu (**OpenScope-2C53T PC-Link**) or run `./start_linux.sh` (`--lan` for WiFi/tablet, `--demo` without hardware).

---

## Flashing the Firmware

Prebuilt, SHA-256 verified firmware binaries are included right inside [`firmware_bin/`](firmware_bin/):
- **`openscope-2c53t-ownfpga-meter-pclink.bin`** *(recommended — open FPGA + full 12-function DMM + PC-Link)*
- **`openscope-2c53t-coldtrace-meter-pclink.bin`** *(stock FPGA bitstream fallback + full DMM + PC-Link)*

Once your 2C53T already runs OpenScope (v0.5+ with `fwload`), flashing takes one click over USB-C — no IAP mode required:
- **Windows:** double-click **`flash_windows.bat`** *(flashes `ownfpga` by default; or drag-and-drop another `.bin` / run `flash_windows.bat coldtrace`)*
- **macOS:** double-click **`flash_macos.command`** *(or `./flash_macos.command coldtrace`)*
- **Linux:** `./flash_linux.sh` *(or `./flash_linux.sh coldtrace`)*

> [!IMPORTANT]
> **First time switching to `ownfpga`?** After flashing completes, do **one full power-off cycle** (unplug USB → hold **POWER** until completely off → wait 3 seconds → plug back in) so the GW1N-2 FPGA SRAM clears and loads the new open-source bitstream cleanly.

Want to build the firmware yourself from source? Check [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

---

## Electrical Safety

> [!CAUTION]
> - The **Multimeter (`SD7502`)** is **galvanically isolated** (`π122U31`).
> - **CH1 BNC GND, CH2 BNC GND, GEN GND, and USB-C GND are all tied together!**
> - When measuring grounded equipment, vehicles, or bridged amplifiers, **run your laptop on battery** or use a **USB isolator**.
> - For **Bridged (BTL) amplifiers**, **NEVER** clip a probe ground lead to speaker `(-)`. Clip probe GND to supply/common GND only, connect `CH1 → SPK+` and `CH2 → SPK−`, and select **Bridged / BTL (`CH1 − CH2`)** mode.

---

## License & Credits

- Released under **GPL-3.0-or-later** ([`LICENSE`](LICENSE)).
- Huge thanks to [`DavidClawson/OpenScope-2C53T`](https://github.com/DavidClawson/OpenScope-2C53T) — this project builds directly on top of its open firmware, FPGA work, `openscope_host` protocol, and `cdc_flash.py` flasher.

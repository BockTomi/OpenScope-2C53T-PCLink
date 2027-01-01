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
  <b><a href="#inside-the-interface--extra-scope-features">Interface &amp; Scope Extras</a></b> ·
  <b><a href="#probe-calibration--amplifier-benchmark">Probe Cal &amp; Amp Bench</a></b> ·
  <b><a href="#esp32-s3-portable-wifi-bridge-laptop-free">ESP32-S3 WiFi Bridge</a></b> ·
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
- **No PC-side cursors, math, noise filtering, probe compensation helper, or protocol decoders**, and no easy way to run an automated **amplifier Bode sweep & RMS power test**.

**OpenScope-2C53T PC-Link Cockpit** fixes all of that. Plug in a single USB-C cable and your 2C53T becomes a **real simultaneous 3-in-1 benchtop workstation**: live 2-channel oscilloscope, galvanically isolated 12-function multimeter, and signal generator — all running at the same time on a clean 60 FPS dashboard (with instant **EN ⇄ HU** switching and a 1-click **`📶 WiFi`** button for viewing/controlling from a phone or tablet).

> [!WARNING]
> **For the FNIRSI 2C53T only.** Never flash these binaries to a 2C23T, 2C53P, or any other model.
>
> **STOP — Back up your 4 KB factory calibration (`0x08006000`) AND verify its CRC32 first!** Every 2C53T has unique factory calibration data that **cannot be recreated** if lost — see [Step 0: Mandatory Backup & Checksum Verification](#flashing-the-firmware) before flashing anything.

---

## Inside the Interface & Extra Scope Features

<p align="center">
  <img src="docs/images/cockpit-scope-extras.png" alt="Extra scope features: draggable CH1/CH2 offsets, purple CH1-CH2 Math trace, interactive T1/T2 and V1/V2 cursors, DSP noise filter, and live FFT" width="100%">
</p>

The Cockpit is laid out like a real benchtop scope so everything you touch frequently is one click or drag away:

### 1. Interactive 60 FPS Oscilloscope Canvas
- **Direct On-Canvas Dragging:**
  - Drag the **`1`** and **`2`** ground arrows on the left edge up or down to position CH1/CH2 vertically (double-click any arrow to snap back to `0 V`, or hit **`Center`** / **`Split ±2`**).
  - Drag the yellow **`T`** trigger handle on the right edge to set the exact hardware trigger voltage (with **`0 V`** and **`50%`** auto-mid shortcuts and anti-snapback protection).
  - **Mouse-wheel zoom** right over the waveform to step through the hardware 1-2-5 Timebase (`200 ns/div` to `50 ms/div`).
- **Independent Per-Channel X-Zoom (`X 1×` – `16×`):** Zoom CH1 and CH2 horizontally independently in the Channels card while the hardware keeps both channels captured simultaneously and phase-locked.
- **Interactive Cursors (`T1 / T2` & `V1 / V2`):** Toggle **`Cursors`** in the measurement strip and drag the vertical/horizontal dashed lines directly on the signal for live **`Δt`**, **`1/Δt` (Hz)**, and **`ΔV`** readouts.
- **Live Math Channel (`SUB / ADD / MUL`):** Plot **`CH1 − CH2`** (differential / bridged BTL), `CH2 − CH1`, `CH1 + CH2`, or `CH1 × CH2` in purple with its own live `Vpp / Vrms / Vavg` strip.
- **3-Layer Noise Filtering & Readout Stabilization (`Filter` row):**
  - **Zero-phase DSP Low-Pass (`Off / Light / Medium / Strong`):** 3-, 5-, and 9-tap symmetric filters smooth out 8-bit ADC quantization hash without shifting edges.
  - **PC Multi-Frame Averaging (`Avg 1× / 4× / 8× / 16×`):** Drops random noise by $\sqrt{N}$ on triggered periodic signals (automatically resets on scale/timebase change so traces never smear).
  - **Adaptive Readout Smoothing (`✓ Smooth`):** Stops `Vpp / Vrms / Vavg / Freq / Duty` from flickering 30 times a second, while snapping instantly if you probe a different voltage (>28% jump).
  - **Hardware FPGA Acquisition (`Acquire`):** Switch live between **`Normal`**, **`Peak Detect`** (catches narrow glitches), and **`Average`** right in the open-source FPGA.

### 2. Top Toolbar — Control, Recording & 1-Click WiFi
- **`RUN / STOP`, `SINGLE`, `AUTO`** + **`Scope + DMM`** simultaneous mode toggle.
- **`● Record` & `Recordings`:** Captures synchronized oscilloscope frames + multimeter samples to disk with timeline scrubbing replay and **CSV / NPZ / DMM CSV** export, plus 1-click **`PNG`** screenshot export.
- **`⬆ FW` (In-UI Firmware Updater):** Check GitHub for the latest firmware with one click, download & verify **SHA-256 + on-device CRC32** automatically (or select any custom local `.bin` file), and flash straight to the 2C53T over USB-C while PC-Link cleanly releases and reconnects the serial port.
- **`📶 WiFi` (1-Click LAN Sharing):** Dynamically opens your local network interface (e.g. `http://192.168.x.x:8765`) with a clickable copy-to-clipboard badge so you can view and control the scope from a phone or tablet on the same WiFi. Turning it off immediately closes the LAN port.
- **`Demo` & `EN ⇄ HU`:** Try the whole Cockpit without hardware, and switch between English and Hungarian live.

### 3. Right Sidebar — Always-On 3-in-1 Controls
- **Isolated Multimeter Card (`SD7502`):** Large high-contrast digits, `HOLD` / `REL` / `RST`, live `Min / Max`, green **`TREND`** graph, live mode switching (`DC V`, `AC V`, `mA`, `A`, `Ω`, `Continuity`, `Diode`, `Capacitance`, `Temp`) even while scoping, plus a 1-click **Fullscreen DMM** view.
- **Channels & Math / Timebase & Trigger / Signal Generator (`GEN`):** Full remote control of every channel setting, trigger mode/edge/level/X-position, and the simultaneous built-in Signal Generator (`Sine`, `Square`, `Triangle`, `Sawtooth`, `Pulse`, `Noise` up to `25 kHz` / `3.3 Vpp`).

### 4. Collapsible Bottom Analysis Drawer (4 Tabs)
- **`FFT Spectrum`:** Live dBV spectrum (`Hann`, `Hamming`, `Blackman`, `Rect`) on CH1, CH2, or Math with parabolic peak frequency and coarse THD%.
- **`Protocol Decoder`:** 5 software decoders with timestamped frame tables — **CAN 2.0A/B** (125k–1M with bit-destuffing & CRC-15), **LIN 1.3/2.x**, **UART**, **I2C**, and **SPI**.
- **`Amp Benchmark`** & **`Probe Cal`** — see below! *(Expandable with `⤢` and auto-fits above the drawer even in fullscreen.)*

---

## Probe Calibration & Amplifier Benchmark

| 1-Click Probe Calibration (`Probe Cal`) | Amplifier Benchmark (`Amp Benchmark`) |
|---|---|
| ![Live Probe Calibration with zoomed corner overlay and compensation guide](docs/images/cockpit-probe-cal.png) | ![Amplifier Benchmark with 20 Hz to 20 kHz Bode sweep, RMS power, DC offset, and slew rate](docs/images/cockpit-amp-bench.png) |
| Uses the built-in **1 kHz / 3.0 Vpp** square wave (`GEN`) to guide 10× probe trimmer adjustment in real time: live zoomed corner overlay against an ideal square wave (always analyzed on raw unfiltered samples), **Under / Optimal / Over** visual guide, automatic **1× / 10× switch mismatch detection**, 0 V offset check, and 1-click restore on exit. | Measures **any audio amplifier** — both **Normal / Single-Ended (`CH1`/`CH2`)** and **Bridged / BTL (`CH1 − CH2`)** — with an automated **20 Hz – 20 kHz Bode sweep** (`-3 dB` cutoffs & flatness), live/ramp **RMS power** (`8 / 4 / 2 / 1 Ω`) with `1% / 10%` clipping detection, efficiency (`η %`) via the isolated DMM, output DC offset, 1 kHz slew rate, and a **1-click printable HTML/SVG report**. |

---

## Unified Custom Firmware (`firmware_bin/` & `firmware_patch/`)

Everything runs on top of a unified custom build of `OpenScope-2C53T` (prebuilt SHA-256 verified `.bin` files included):
- **Open-source FPGA (`ownfpga`) + full 12-function multimeter** in a single image.
- **Simultaneous Scope + Isolated DMM:** Keeps `PC11` + `USART2` alive in Scope mode without touching CH1/CH2 relays, and shows a compact live DMM pill on the 2C53T LCD too.
- **Simultaneous Remote Signal Generator (`GEN`)** + **true factory 0 V zero-point export**.

---

## Quick Start (Windows, macOS, Linux)

All you need is **Python 3.10+**. The GPL-3.0 OpenScope wire-protocol layer (`openscope/`) is already bundled — no second clone needed.

> [!NOTE]
> **Platform testing status:** Currently tested live on **Linux** with real FNIRSI 2C53T hardware. The **Windows** and **macOS** installers, launchers, and USB flash scripts are included and pass automated GitHub Actions CI, **but have not yet been tested on physical Windows or macOS machines** — if you try them, feedback and issue reports are very welcome!

### Windows (10 / 11)
1. Install [Python 3.10+](https://www.python.org/downloads/) — make sure to check **"Add Python to PATH"**.
2. Clone or download this repository as a ZIP and unzip it.
3. Double-click **`install_windows.bat`** — sets up `.venv`, installs packages, and puts an **OpenScope-2C53T PC-Link** shortcut on your Desktop.
4. Start it from the Desktop shortcut or **`start_windows.bat`** *(or toggle `📶 WiFi` directly inside the UI; pass `--demo` to try without hardware)*.

> [!TIP]
> Windows 10 and 11 automatically load `usbser.sys` for the Artery AT32 Virtual COM Port (`VID:2E3C PID:5740`) — no third-party USB driver needed.

### macOS (Apple Silicon & Intel)
1. Make sure Python 3.10+ is installed (`brew install python` or python.org).
2. If downloaded as a ZIP, open Terminal in the folder once to make the scripts executable:
   ```bash
   chmod +x install_macos.command start_macos.command flash_macos.command
   ```
3. Double-click **`install_macos.command`**, then launch with **`start_macos.command`**.

### Linux (Ubuntu / Pop!_OS / Debian / Arch / Fedora)
```bash
git clone https://github.com/BockTomi/OpenScope-2C53T-PCLink.git
cd OpenScope-2C53T-PCLink
chmod +x install_linux.sh start_linux.sh flash_linux.sh
./install_linux.sh
```
- If prompted, add yourself to `dialout` once (`sudo usermod -aG dialout $USER`, then log out and back in) for rootless USB access.
- Launch from your app menu (**OpenScope-2C53T PC-Link**) or run `./start_linux.sh` (`--demo` without hardware).
- If you enable **`📶 WiFi`** and your Linux firewall (`ufw`) blocks phones/tablets, allow port `8765` once:
  ```bash
  sudo ufw allow 8765/tcp comment "OpenScope-2C53T PC-Link WiFi"
  ```

---

## Flashing the Firmware

> [!CAUTION]
> ### Step 0 (MANDATORY before flashing any custom firmware): Factory Calibration Backup & CRC32 Check
> If your 2C53T is still on **stock FNIRSI firmware** (or you haven't backed up your calibration yet), **DO NOT skip this step!**
> 1. Follow the official [`OpenScope-2C53T` calibration backup guide](https://github.com/DavidClawson/OpenScope-2C53T/blob/main/docs/install.md#back-up-your-factory-calibration-first) using **`caldump`** in IAP mode (`MENU + Power`).
> 2. Save the **4 KB calibration dump (`0x08006000`)** to **two separate locations** (e.g. local disk + cloud/USB stick).
> 3. **Verify the CRC32:** make sure the **CRC32 displayed on the 2C53T LCD** matches the CRC32 of your saved 4 KB `.bin` file!
>    ```bash
>    # Linux / macOS / Windows (Python) — verify saved calibration CRC32:
>    python3 -c "import zlib,sys; print(f'{zlib.crc32(open(sys.argv[1],\"rb\").read()):08X}')" your-calibration-backup.bin
>    ```

### Step 1: Verify Firmware Image Integrity (SHA-256 / CRC32)
Prebuilt firmware binaries are inside [`firmware_bin/`](firmware_bin/):
- **`openscope-2c53t-ownfpga-meter-pclink.bin`** *(recommended — open FPGA + full 12-function DMM + PC-Link)*
- **`openscope-2c53t-coldtrace-meter-pclink.bin`** *(stock FPGA bitstream fallback + full DMM + PC-Link)*

Always verify the `.bin` checksum against [`firmware_bin/SHA256SUMS.txt`](firmware_bin/SHA256SUMS.txt) before flashing:
```bash
# Linux / macOS:
(cd firmware_bin && sha256sum -c SHA256SUMS.txt)
# Windows (PowerShell):
Get-FileHash firmware_bin\openscope-2c53t-ownfpga-meter-pclink.bin -Algorithm SHA256
```
*(During USB-C flashing, `cdc_flash.py` also stages the firmware into the external W25Q flash slot and automatically verifies its **CRC32** on-device before overwriting the active application.)*

### Step 2: Flash over USB-C (No IAP Mode Required once OpenScope v0.5+ is installed)
- **Windows:** double-click **`flash_windows.bat`** *(flashes `ownfpga` by default; or drag-and-drop another `.bin` / run `flash_windows.bat coldtrace`)*
- **macOS:** double-click **`flash_macos.command`** *(or `./flash_macos.command coldtrace`)*
- **Linux:** `./flash_linux.sh` *(or `./flash_linux.sh coldtrace`)*

> [!IMPORTANT]
> **First time switching to `ownfpga`?** After flashing completes, do **one full power-off cycle** (unplug USB → hold **POWER** until completely off → wait 3 seconds → plug back in) so the GW1N-2 FPGA SRAM clears and loads the new open-source bitstream cleanly.

Want to build the firmware yourself from source? Check [`firmware_patch/BUILD.md`](firmware_patch/BUILD.md).

---

## ESP32-S3 Portable WiFi Bridge (Laptop-Free)

For automotive diagnostics (e.g., cranking tests from the driver's seat while the 2C53T stays under the hood) or portable use without a laptop, plug an external **ESP32-S3-DevKitC-1** into the 2C53T USB-C port — zero soldering or enclosure modification required!

- **Plug-and-play USB-C OTG Host:** connect the DevKitC-1 `USB` (OTG) port to the 2C53T USB-C port and power the `UART` port from a powerbank or 5 V USB charger.
- **Hotspot + Local WiFi + `http://openscope.local` (mDNS):** toggle `Auto / AP Only / Local WiFi` directly from the 2C53T **`Settings → WiFi Bridge`** LCD menu, with live IP, client count, dynamic AP password display, and optional 1S Li-Po ESP32 battery `%`.
- **Full Responsive Mobile, Landscape & Desktop WebUI:** live **Multimeter Timeline chart** (`30s / 1m / 3m`), `MIN/MAX/Δ` cranking hold, instant green **`SHORT`** continuity indicator, full **Oscilloscope** control (`Time / FFT / Split / Waterfall / XY`, `Fixed / Autofit`, hardware `Pos ▲/▼`), **Signal Generator (`Gen`)**, and **`☀` Screen Wake Lock**.

Full wiring, optional `GPIO4` 1S Li-Po divider, and PlatformIO flashing guide: **[`esp32_bridge/README.md`](esp32_bridge/README.md)**.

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

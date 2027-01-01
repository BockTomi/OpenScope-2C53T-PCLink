# OpenScope-2C53T — ESP32-S3 Portable WiFi Bridge

Laptop-free wireless display & full remote control for the **FNIRSI 2C53T** (running our `OpenScope-2C53T` `FEATURE_PCLINK` firmware), built for automotive diagnostics (e.g., cranking tests from the driver's seat while the 2C53T stays under the hood) and portable bench use.

## Features

- **Zero-modification USB-C OTG Host:** plugs directly into the FNIRSI 2C53T USB-C port (`VID 0x2E3C / PID 0x5740`, CDC-ACM with DTR/RTS).
- **3 WiFi Modes + Captive Portal + mDNS:**
  - **`Auto`**: tries your saved home/garage WiFi for 10 s, then automatically falls back to Hotspot (`AP`) mode.
  - **`AP Only`**: standalone hotspot **`OpenScope-2C53T`** (default password **`openscope`**, IP `192.168.4.1`, Captive Portal).
  - **`Local WiFi (STA)`**: connects to your saved router/workshop WiFi.
  - **Built-in RFC 6762 mDNS (`http://openscope.local`):** works on your local WiFi without typing or tracking IP addresses.
- **2C53T `Settings → WiFi Bridge` LCD Menu:**
  - Toggle `Auto` / `AP Only` / `Local WiFi` directly from the 2C53T buttons.
  - Live display of connection status, `http://192.168.x.x` IP, connected phone count, **ESP32 battery %** (or `USB`), and **live AP password sync** (`AP: OpenScope-2C53T` + `Pass: ...` in AP mode, automatically updated when changed in the WebUI).
- **Instant Hardware Continuity (`Beep`) Feedback:**
  - Fast `PC3 / EXINT3` buzzer detection (~30 ms) immediately turns both the 2C53T LCD and the phone WebUI green with **`SHORT`** before the slower DMM UART reading arrives.
- **Full Responsive Mobile, Landscape & Desktop Cockpit WebUI (`20 KB` gzip, bilingual HU ⇄ EN):**
  - **Multimeter:** giant digits, `MIN / MAX / Δ` cranking hold, **live scrolling Timeline chart** (`30s / 1m / 3m`, Pause/Clear, green `SHORT` bands), `HOLD` / `REL Δ`, 11 DMM functions, and LCD+Web synchronized `Big / Graph / Stats / Fuse / Limits` layouts.
  - **Oscilloscope:** 4 compact control sub-tabs (`Basic`, `CH1/2` with direct hardware `Pos ▼ / 0 / Pos ▲`, `Trigger` level & X-pos sliders with live guides + `SoftTrig`, `Advanced`: `Normal / Peak / Avg`, synchronized `Fixed / Autofit`, `Persist`, live purple `Math`, LCD+Web synchronized `Time / FFT / Split / Waterfall / XY`, `Readout`, Flash Save) + `Vpp / Vrms / Avg / Freq / Duty%`.
  - **Signal Generator (`Gen`):** full remote control (`0.1 Hz – 25 kHz`, 8 waveforms, amplitude, DC offset, duty cycle).
  - **Screen Wake Lock (`☀`):** keeps the phone display awake even over plain `http://` (native Wake Lock API + embedded 1.5 KB H.264 MP4 fallback).

## Hardware Requirements

- **ESP32-S3-DevKitC-1** (native USB-OTG Host — **ESP32 / ESP32-C3 / ESP32-C5 do NOT have USB Host**). Verified on ESP32-S3 N16R8 (compatible with 4 MB / 8 MB / 16 MB DevKitC-1 variants).
- **Wiring (zero modification to the 2C53T):**
  1. **`UART` USB-C port** on DevKitC-1 → **5 V power** (powerbank, 12 V → 5 V car USB charger, or PC for flashing/debug logs).
  2. **`USB` (OTG) USB-C port** on DevKitC-1 → **FNIRSI 2C53T USB-C port** via a short USB-C OTG cable/adapter (or USB-C male → USB-A female OTG + USB-A → USB-C cable).
  - *VBUS note:* Since the 2C53T is self-powered from its internal Li-Po battery, standard DevKitC-1 boards enumerate it directly without VBUS jumpers. If a clone board requires VBUS on the OTG port, use an OTG Y-power cable or bridge `USB-OTG` (never feed external 5 V while connected to a PC with `IN-OUT` bridged!).
- **Optional 1S Li-Po / 18650 Battery Status (`GPIO4` / `ADC1_CH3`):**
  - Wire a 1:1 divider: `VBAT+ ── 100 kΩ ── GPIO4 ── 100 kΩ ── GND` (optional `100 nF` cap from GPIO4 to GND).
  - When no divider is connected, a two-step pulldown check automatically detects the floating pin and displays **`USB`** (never fake percentages). Once wired, both the **phone WebUI** and the **2C53T `Settings → WiFi Bridge` LCD** display the live ESP32 battery `%` (and voltage on the phone).

## Build & Flash (PlatformIO + ESP-IDF)

```bash
cd esp32_bridge

# Optional: rebuild embedded gzipped web UI after editing web/index.html or web/logic.mjs
python3 tools/build_web.py

# Build firmware
pio run

# Plug ESP32-S3-DevKitC-1 via its UART USB-C port and flash:
pio run -t upload
```

## Usage

1. **First boot (Hotspot / AP mode):**
   - Connect your phone to WiFi **`OpenScope-2C53T`** (default password: **`openscope`**).
   - Open **`http://192.168.4.1`** or **`http://openscope.local`** (or tap the captive portal notification).
2. **Switch between AP / Local WiFi (`STA`) / `Auto`:**
   - Use the phone's **WiFi** tab to scan networks, save your local WiFi SSID/password, or customize the AP password (8+ chars).
   - Toggle **`Auto` / `AP Only` / `Local WiFi`** anytime directly from the **FNIRSI 2C53T** (`MENU` hold → `Settings` → **`WiFi Bridge`**).
3. **Failsafe (`BOOT` button on DevKitC-1):**
   - **Short press:** toggle `AP ↔ Auto`.
   - **Hold 5 seconds:** reset WiFi to `AP` mode with default password `openscope`.

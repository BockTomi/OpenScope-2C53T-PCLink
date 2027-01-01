# OpenScope-2C53T — ESP32-S3 Portable WiFi Bridge

Laptop-free wireless display & remote control for the **FNIRSI 2C53T** (running our `OpenScope-2C53T` `FEATURE_PCLINK` firmware), built for automotive diagnostics (e.g., cranking tests from the driver's seat while the 2C53T stays under the hood).

## Hardware Requirements

- **ESP32-S3-DevKitC-1** (native USB-OTG Host — **ESP32 / ESP32-C3 / ESP32-C5 do NOT have USB Host**).
- **Wiring (zero modification to the 2C53T):**
  1. **`UART` USB-C port** on DevKitC-1 → **5 V power** (powerbank or 12 V → 5 V car USB charger; also used for flashing).
  2. **`USB` (OTG) USB-C port** on DevKitC-1 → **FNIRSI 2C53T USB-C port** via a short USB-C OTG cable/adapter (or USB-C male → USB-A female OTG + USB-A → USB-C cable).
  - *DevKitC-1 VBUS note:* Standard Espressif DevKitC-1 boards have a Schottky diode on the `USB` OTG VBUS line; since the 2C53T is self-powered from its internal Li-Po battery, test enumeration as-is first. If your clone board (e.g., YD-ESP32-S3) requires VBUS on the OTG port, use an OTG Y-power cable or bridge the `USB-OTG` jumper (never feed external 5 V while connected to a PC with `IN-OUT` bridged!).
- **Optional 1S Li-Po / 18650 Battery Status (`GPIO4` / `ADC1_CH3`):**
  - Wire a simple 1:1 divider: `VBAT+ ── 100 kΩ ── GPIO4 ── 100 kΩ ── GND` (optional `100 nF` cap from GPIO4 to GND).
  - When no divider is connected, the bridge automatically detects the floating pin and displays **`USB`** (never fake percentages). Once wired, both the **phone WebUI** and the **2C53T `Settings → WiFi Bridge` LCD** display the live ESP32 battery `%` (and voltage on the phone).

## Build & Flash (PlatformIO + ESP-IDF)

```bash
# Optional: rebuild embedded gzipped web UI after editing web/index.html or web/logic.mjs
python3 tools/build_web.py

# Build firmware
~/.platformio/penv/bin/pio run

# Plug ESP32-S3-DevKitC-1 via its UART USB-C port and flash:
~/.platformio/penv/bin/pio run -t upload
```

## Usage

1. **First boot (Hotspot / AP mode):**
   - Connect your phone to WiFi **`OpenScope-2C53T`** (default password: **`openscope`**).
   - Open **`http://192.168.4.1`** (or tap the captive portal notification).
2. **Switch between AP / Local WiFi (`STA`) / `Auto`:**
   - Enter your home/garage WiFi SSID & password (and optional custom AP password) in the phone's **WiFi** tab.
   - Toggle **`Auto` / `AP Only` / `Local WiFi`** anytime directly from the **FNIRSI 2C53T** (`MENU` hold → `Settings` → **`WiFi Bridge`**), where the live status, `http://192.168.x.x` IP address, client count, and ESP32 battery `%` are displayed.
3. **Failsafe (`BOOT` button on DevKitC-1):**
   - **Short press:** toggle `AP ↔ Auto`.
   - **Hold 5 seconds:** reset WiFi to `AP` mode with default password `openscope`.

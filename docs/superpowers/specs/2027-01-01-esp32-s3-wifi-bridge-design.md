# OpenScope-2C53T — ESP32-S3 Portable WiFi Bridge Design Spec

**Date:** 2027-01-01  
**Status:** Draft (Pending Review & Approval)  
**Target Hardware:** FNIRSI 2C53T (`OpenScope-2C53T` custom `FEATURE_PCLINK` firmware) + **ESP32-S3-DevKitC-1** (external USB-C OTG Host) + Smartphone Browser (Android / iOS)

---

## 1. Intent & Why

During automotive troubleshooting — especially one-person tasks like cranking the engine from the driver's seat to watch battery voltage drop, starter draw, crank/cam sensor signals, or alternator ripple — positioning the FNIRSI 2C53T so its LCD is visible from the cabin is awkward or impossible, and hauling out a laptop + USB cable is overkill.

This project replaces the laptop in the field with a tiny, self-contained **ESP32-S3-DevKitC-1 USB-C WiFi Bridge**. The 2C53T stays under the hood clipped to the vehicle, the ESP32-S3 plugs straight into the 2C53T's USB-C port (no opening or soldering the 2C53T), and the user views and operates the instrument live on their phone browser over WiFi.

---

## 2. Goals, Non-Goals & Anti-Goals

### Goals
- **Laptop-free wireless display** on any smartphone browser (Android/iOS, no native app install).
- **Zero hardware modification to the FNIRSI 2C53T:** external plug-and-play connection via USB-C (ESP32-S3 native USB-OTG Host talking to the 2C53T's AT32 USB CDC ACM port `0x2E3C:0x5740`).
- **Lean, automotive-first mobile UI** with large thumb-friendly controls (usable with dirty/gloved hands in daylight or a dim garage):
  - **Big Multimeter view** with live **MIN / MAX** hold & 1-tap Reset (ideal for cranking voltage drop tests) + DMM mode switching + Dual DMM support.
  - **Live 2-channel Oscilloscope view** with essential controls (`RUN/STOP`, `AUTO`, `CH1/CH2` enable/Vdiv/coupling/probe, `Timebase`, `Trigger` Auto/Normal/Single + edge, `Dual DMM` badge, key readouts `Vmin/Vmax/Vpp/Vavg/Freq` + clipping warning).
  - **WiFi Settings page** on the web UI for text entry (local WiFi SSID + password with network scan, AP SSID + password, WiFi mode selection), persisted in ESP32-S3 NVS flash.
- **On-device WiFi control & status on the 2C53T LCD:** a compact `Settings → WiFi Bridge` sub-menu on the 2C53T where the user can switch between `Auto`, `AP`, and `Local WiFi (STA)` using the scope's physical buttons and immediately read the ESP32-S3's live connection status and IPv4 address.
- **Never-locked-out WiFi behavior:** `Auto` mode falls back to AP if the saved WiFi is unavailable, and a physical failsafe (2C53T menu switch OR 5-second hold of the DevKitC-1 `BOOT` button) always recovers AP mode.
- **Full backwards compatibility:** laptop PC-Link (`openscope_pclink`) continues to work identically with zero regressions, and the ESP32-S3 bridge still functions cleanly (in pure bridge mode) even if plugged into an older OpenScope firmware without the WiFi menu keys.

### Non-Goals
- No heavy PC-Link analysis features on the ESP32-S3 (no FFT, Bode plot, Amp Bench, CAN/LIN/UART/I2C/SPI protocol decoders, or session recording to disk). Those remain in the laptop PC-Link Cockpit.
- No 2C53T firmware flashing over WiFi in this phase.
- No ESP32-C5 or ESP32-C3 support (verified from Espressif datasheets: neither chip has a USB-OTG Host peripheral).
- No internal soldering / UART mod inside the 2C53T case.

### Anti-Goals (Failure Modes to Prevent)
- **WiFi lockout:** entering a wrong local WiFi password must never leave the dongle unreachable without reflashing.
- **Stalling the 2C53T USB CDC pipeline:** WiFi bursts or slow browser clients must never block USB CDC reads/writes or trigger `usb_tx_stalls` / CDC self-heal loops on the 2C53T.
- **Corrupting or breaking laptop PC-Link:** adding WiFi keys to `esp_comm` must stay strictly within `ESP_STATE_MAX_LEN` and keep all existing host C tests and Python wire-contract tests passing.
- **False voltage/clipping readings:** mobile UI scaling must respect the 2C53T hardware ADC rail thresholds (`ADC_RAIL_LO = 3`, `ADC_RAIL_HI = 227`) and `ESP_KEY_CH_ZERO` / `probe` factor, matching `dsp.py`.

---

## 3. Approaches Considered

### Option A — Integrated 2C53T Menu + ESP32-S3 USB-Host WiFi Bridge *(Selected)*
- **Design:** Build the ESP32-S3 USB-OTG Host + WiFi + Mobile WebUI firmware, AND add a small, self-contained `Settings → WiFi Bridge` sub-menu + 4 `esp_comm` TLV keys (`0x60..0x63`) to our custom 2C53T `FEATURE_PCLINK` firmware.
- **Tradeoffs:** Requires flashing a small update to the 2C53T (15 seconds via the existing PC-Link `⬆ FW` updater) in addition to flashing the ESP32-S3. In exchange, the user gets direct AP/STA/Auto switching from the 2C53T's buttons AND sees the router-assigned IP address right on the 2C53T LCD in STA mode — solving discovery completely without needing mDNS or checking a router. Also degrades gracefully if plugged into an unmodified OpenScope firmware.
- **Why chosen:** Directly matches the user's requested workflow (text config in web UI, mode toggle + visibility on the FNIRSI menu) with minimal firmware footprint (~15 bytes in `STATE`, one clean sub-menu page).

### Option B — ESP32-S3 Only (2C53T Firmware Untouched)
- **Design:** Keep the 2C53T firmware completely untouched; control AP/STA switching solely via the ESP32-S3's physical `BOOT` button and Auto-fallback timeout.
- **Tradeoffs:** Faster initial bring-up and zero 2C53T firmware changes, but no on-scope WiFi toggle and no IP address display on the 2C53T LCD when connected to a workshop/home router (Android mDNS `.local` is notoriously unreliable).
- **Why rejected:** Misses the user's explicit goal of toggling WiFi mode and checking status from the FNIRSI menu.

---

## 4. Hardware & Wiring Constraints (ESP32-S3-DevKitC-1)

- **Dual USB-C ports on ESP32-S3-DevKitC-1:**
  - **`UART` USB-C port:** Used for flashing firmware from Linux (`pio run -t upload`), serial debug logs, and **5 V power input** in the field (from a small USB powerbank or 12 V → 5 V car USB charger).
  - **`USB` (native OTG, GPIO19 `D-` / GPIO20 `D+`) USB-C port:** Acts as **USB Full-Speed Host** connected to the FNIRSI 2C53T via a short USB-C OTG cable/adapter (or USB-C male-to-A female OTG + USB-A-to-C cable).
- **5 V VBUS note for DevKitC-1 variants:**
  - Standard Espressif ESP32-S3-DevKitC-1 boards have an isolation Schottky diode on the `USB` port's VBUS, so VBUS is not automatically sourced out of the `USB` OTG port when powered from the `UART` port. Clone boards (e.g., YD-ESP32-S3) often have `USB-OTG` / `IN-OUT` solder jumpers for this.
  - Because the FNIRSI 2C53T is self-powered by its internal Li-Po battery, the hardware bring-up checklist will verify whether the 2C53T enumerates with the user's exact DevKitC-1 board as-is, or if VBUS needs to be bridged/supplied (via a USB-C OTG Y-power cable or the board's `USB-OTG` jumper). **Safety rule:** never connect both PC USB power and an external 5 V supply with `IN-OUT` bridged.
- **2C53T USB CDC ACM requirements (verified from `usb_debug.c`):**
  - Target device: `VID = 0x2E3C`, `PID = 0x5740` (Artery AT32F403A Virtual COM Port, Full Speed).
  - On enumeration, the ESP32-S3 USB Host MUST issue `CDC_SET_LINE_CODING` (`115200 8N1`) and **`CDC_SET_CONTROL_LINE_STATE` (`wValue = 0x0003`, DTR=1, RTS=1)** because `usb_debug.c` spies on DTR to treat the host as active.
  - The 2C53T's CDC self-heal mechanism (`issue #39`) may perform a soft USB reconnect on stalled transfers; the ESP32-S3 USB Host task must cleanly survive disconnect/re-enumeration loops without leaking transfers or rebooting.

---

## 5. System Architecture

### 5.1 Extended Protocol Contract (`esp_comm` v1, Backwards-Compatible)

Four new keys are added under `#ifdef FEATURE_PCLINK` in `esp_comm.h`, `esp_comm.c`, `remote_ops.c`, and mirrored in `openscope_pclink/protocol_ext.py` (total `STATE` overhead: 15 bytes, well inside `ESP_STATE_MAX_LEN = 320`):

| Key ID | Name | Type | Writable | Semantics |
|---|---|---|---|---|
| `0x60` | `ESP_KEY_WIFI_MODE` | `u8` | RW | Desired bridge mode: `0 = Auto`, `1 = AP`, `2 = STA` |
| `0x61` | `ESP_KEY_WIFI_STATE` | `u8` | RW | Live bridge state reported by ESP32-S3: `0 = Off/No Bridge`, `1 = AP Active`, `2 = STA Connecting`, `3 = STA Connected`, `4 = AP Fallback`, `5 = STA Error` |
| `0x62` | `ESP_KEY_WIFI_IP` | `u32` | RW | Active IPv4 packed little-endian (`a \| b<<8 \| c<<16 \| d<<24`, e.g. `192.168.4.1` → `0x0104A8C0`), `0` if none |
| `0x63` | `ESP_KEY_WIFI_CLIENTS` | `u8` | RW | Number of connected WebSocket browser clients (`0..255`) |

#### Two-Way Sync & Ownership Rules (No Ping-Pong Loops)
1. **Persistent source of truth:** The ESP32-S3's NVS flash stores `wifi_mode`, `sta_ssid`, `sta_pass`, `ap_ssid`, `ap_pass`. The 2C53T holds `wifi_mode/state/ip/clients` in volatile RAM only (not persisted to 2C53T flash).
2. **Bridge attach handshake:** When ESP32-S3 opens the 2C53T CDC port:
   - It queries `CMD_GET_STATE`. If key `0x60` is absent, ESP32-S3 sets `scope_has_wifi_menu = false` and skips all `0x60..0x63` writes (graceful fallback for unmodified firmware).
   - If key `0x60` is present, ESP32-S3 pushes its current NVS `wifi_mode` + live `wifi_state`, `wifi_ip`, `wifi_clients` to the 2C53T via `CMD_SET_PARAM` and records `last_synced_mode = current_mode`.
3. **User changes mode on the 2C53T LCD:**
   - The 2C53T updates its RAM `wifi_mode`. On the next regular `CMD_GET_STATE` poll (~1 Hz), ESP32-S3 sees `scope_wifi_mode != last_synced_mode`, saves the new mode to NVS, applies the WiFi transition, sets `last_synced_mode = scope_wifi_mode`, and writes back updated `WIFI_STATE` + `WIFI_IP`.
4. **User changes mode in the phone WebUI:**
   - ESP32-S3 saves the new mode to NVS, updates `last_synced_mode`, applies the WiFi transition, and immediately pushes `WIFI_MODE`, `WIFI_STATE`, and `WIFI_IP` to the 2C53T.
5. **Heartbeat & Unplug detection (2C53T side):**
   - Every write to `WIFI_STATE` (pushed on change + every **5 s** as a keepalive by ESP32-S3) refreshes `wifi_bridge_last_ms` on the 2C53T.
   - If `now_ms - wifi_bridge_last_ms > 12000` (cable unplugged or laptop connected instead), the 2C53T treats the bridge as absent (`No Bridge`, IP cleared).

### 5.2 FNIRSI 2C53T Firmware Changes (`repo/firmware/`)

- **Settings Menu (`settings_ui.c`, `input_handler.c`, `ui.h`):**
  - Add top-level Settings item `"WiFi Bridge"` (guarded by `#ifdef FEATURE_PCLINK`) opening `settings_depth = 7`.
  - `draw_settings_wifi()` displays:
    - Row 0 (editable via `LEFT`/`RIGHT`/`OK`): **Mode:** `Auto` / `AP Only` / `Local WiFi` (disabled/dimmed hint if no bridge attached, or still toggleable once bridge connects).
    - Status line: **Status:** `AP Ready` / `Connecting...` / `Connected` / `AP Fallback` / `STA Error` / `No Bridge`
    - IP line: **URL:** `http://192.168.x.x` (in highlight color when connected)
    - Clients line: **Clients:** `N connected` + AP name hint (`AP: OpenScope-2C53T`)
    - Footer: `LEFT/RIGHT: Mode   MENU: Back`
  - **Optional status bar cue:** On non-scope screens (Meter / Settings, where the top bar has free space), show a small `WiFi` badge when `wifi_bridge_alive && wifi_state` is active (`AP` or `STA`); leave the dense Scope top bar untouched so existing channel/timebase/trigger badges are never crowded.
- **Verification & Builds:**
  - Add C unit tests in `firmware/tests/test_pclink_proto.c` covering `0x60..0x63` encode/decode, read/write round-trip, heartbeat timeout logic, and `STATE` buffer headroom (`dropped == 0`).
  - Rebuild both `openscope-2c53t-ownfpga-meter-pclink.bin` and `openscope-2c53t-coldtrace-meter-pclink.bin`, refresh `firmware_patch/openscope-pclink-unified.patch`, and update `openscope_pclink/protocol_ext.py` + `tests/test_protocol_ext.py`.

### 5.3 ESP32-S3 Firmware Architecture (`OpenScope-2C53T-PCLink/esp32_bridge/`)

- **Toolchain & Framework:** PlatformIO (`board = esp32-s3-devkitc-1`, `framework = espidf`, using the locally installed ESP-IDF v5.5.2).
- **Single-image deployment:** The minified + gzipped mobile web UI (`index.html.gz`) is embedded directly into the firmware binary via CMake `EMBED_FILES` — one `pio run -t upload` flashes everything with no separate SPIFFS/LittleFS upload step.
- **Dual-Core FreeRTOS Partitioning:**
  - **Core 1 — USB Host & Scope Protocol Task:**
    - USB Host library daemon task + minimal CDC-ACM driver targeting `0x2E3C:0x5740` (sends `SET_LINE_CODING` 115200 8N1 + `SET_CONTROL_LINE_STATE` DTR/RTS=1, handles disconnect/re-enumerate cleanly).
    - `esp_comm` binary frame encoder/decoder (pure C, shared with Linux host unit tests!) with request/response serialization, command queue from HTTP/WS handlers, and mode-driven adaptive polling (driven solely by the 2C53T's actual hardware `current_mode` + `dual_dmm_enabled`, so no per-tab client arbitration or `UNSUPPORTED_IN_MODE` errors occur):
      - When >=1 WebSocket client is connected:
        - Always poll `CMD_GET_STATE` at ~1 Hz (or immediately after any write).
        - In `MODE_OSCILLOSCOPE`: poll `CMD_GET_WAVEFORM(CH1|CH2)` at up to ~15–20 FPS when `frame_gen` advances; if `dual_dmm_enabled == 1`, also interleave `CMD_GET_METER` at ~8 Hz.
        - In `MODE_MULTIMETER`: poll `CMD_GET_METER` at ~8 Hz (do not poll waveforms).
        - In `MODE_SETTINGS` / `MODE_SIGNAL_GEN`: poll `CMD_GET_STATE` only at ~1 Hz.
      - When 0 WebSocket clients are connected: low-power idle poll (`CMD_GET_STATE` every 1 s + WiFi status heartbeat every 5 s) so the 2C53T LCD stays responsive and battery draw stays minimal.
  - **Core 0 — WiFi Manager, Captive DNS & HTTP/WebSocket Server:**
    - **WiFi Manager (`wifi_mgr`):**
      - Fixed Hotspot AP SSID `OpenScope-2C53T` (keeps the 2C53T LCD AP hint always accurate with zero string-TLV overhead in `esp_comm`), with user-configurable WPA2-PSK **AP password** (default `openscope`, 8+ chars; IP `192.168.4.1`).
      - **`Auto` mode (default):** If `sta_ssid` is saved in NVS, attempt STA connection for 10 s; if connected → `STA Connected` (report router IP); if unreachable/timeout → automatically start AP `OpenScope-2C53T` with state `AP Fallback` (`192.168.4.1`). If no `sta_ssid` is saved → start AP immediately (`AP Active`).
      - **`AP` mode:** Immediately start `OpenScope-2C53T` AP (`192.168.4.1`).
      - **`STA` mode:** Attempt STA connection to saved `sta_ssid`; if it fails or no SSID is saved, report `STA Error` to the 2C53T LCD (and periodically retry every 15 s) while still allowing instant switch back to `AP` from either the 2C53T menu or the DevKitC-1 `BOOT` button.
      - **Hardware failsafe (`BOOT` button, GPIO0):** Short press toggles `AP ↔ Auto`; 5-second hold resets WiFi mode to `AP` with default AP password `openscope` (without erasing saved STA SSID unless desired) and blinks the DevKitC-1 onboard RGB status LED (GPIO48/GPIO38).
      - **Discovery:** Captive Portal DNS responder (UDP port 53 answering `* → 192.168.4.1` in AP mode so phones auto-prompt to open the UI) + mDNS (`openscope.local`) in STA mode + exact IP displayed on the 2C53T LCD.
    - **HTTP + WebSocket Server (`esp_http_server` with `CONFIG_HTTPD_WS_SUPPORT=y`):**
      - `GET /` (and captive portal redirects) → serves gzipped single-page mobile UI (`Content-Encoding: gzip`).
      - `GET /api/wifi` / `POST /api/wifi` → read/save WiFi mode, local WiFi STA SSID/pass, and AP password (AP SSID is fixed to `OpenScope-2C53T`; passwords are never echoed back in cleartext; empty password field leaves saved password unchanged).
      - `GET /api/wifi/scan` → triggers WiFi AP scan and returns JSON list of nearby SSIDs + RSSI for easy selection on phone.
      - `WS /ws` → multiplexed live stream (up to 3 simultaneous phone clients; drop oldest queued frame per client rather than blocking USB task):
        - Text JSON frames: device connection status, `state` snapshot, `meter` readings, and client→bridge control commands (`set_param`, `set_mode`, `button`, `action`).
        - Binary frames: compact header + raw 8-bit ADC sample bytes for CH1/CH2 (zero JSON array bloat over WiFi!).

### 5.4 Mobile Web UI Design (Phone-First, HU / EN)

A single-file, zero-external-dependency, dark high-contrast mobile web app optimized for both portrait (one-handed cranking DMM) and landscape (full-width scope):

- **Tab ↔ 2C53T Hardware Mode Rules (builder-verified design calls):**
  - **Passive initial load:** Opening the page NEVER sends `CMD_SET_MODE` automatically (so opening the URL right after reading the IP from `Settings → WiFi Bridge` does not yank the 2C53T out of Settings). The UI auto-selects `DMM` if the 2C53T is in Meter mode, `Szkóp` if in Scope mode, or shows a clear banner with 1-tap **`Multiméter mód` / `Szkóp mód`** buttons when the 2C53T is in `Settings` or `SigGen`.
  - **Dual DMM preservation:** When the 2C53T is in `Scope` mode with `Dual DMM` enabled, tapping between `DMM` and `Szkóp` tabs keeps the hardware in `Scope + Dual DMM` (no relay clicks, both views stay live simultaneously — even across multiple phones).
  - **Direct mode switch on tap:** When `Dual DMM` is OFF and the user explicitly taps `DMM` while in `Scope` (or taps `Szkóp` while in `Meter`), the UI sends `CMD_SET_MODE` to switch the 2C53T into the requested instrument mode.

1. **Top Status Strip:** USB connection badge (`2C53T OK` / `Waiting USB...`), 2C53T battery %, WiFi mode pill (`AP` / `STA`), `HU/EN` toggle, and tab selector (`DMM` | `Szkóp` | `WiFi`).
2. **DMM Tab (Cranking / Automotive Hero View):**
   - Giant auto-scaling value + unit readout (`12.64 V DC`, readable at arm's length from the driver's seat).
   - Dedicated **MIN / MAX / Δ** strip computed live on the phone with a huge **`Reset Min/Max`** button (perfect for capturing lowest cranking voltage dip + post-start charging voltage!).
   - Quick DMM function buttons (`DC V`, `AC V`, `Ω`, `Beep`, `Diode`, `DC A`, `mA`, `Cap`, `Temp`) + `HOLD` / `REL` + `Dual DMM` switch.
3. **Scope Tab (Compact Automotive Scope):**
   - Responsive HTML5 Canvas (CH1 yellow, CH2 cyan, zero-volt markers, trigger level indicator, hardware rail clip badge when raw samples hit `≤ 3` or `≥ 227`).
   - Optional compact live **DMM overlay pill** when `Dual DMM` is active.
   - Numeric readout strip: `Vmin`, `Vmax`, `Vpp`, `Vavg`, `Freq`.
   - Clean touch control deck: `RUN/STOP`, `AUTO`, `Single` trigger capture, `CH1/CH2` toggle + `V/div` ± + `AC/DC` + `1×/10×`, `Timebase` ±, `Trig` source/edge/mode.
4. **WiFi Tab:**
   - Current link status (Mode, IP, RSSI, USB CDC health, 2C53T FW version).
   - Mode selector: `Auto (Ajánlott)` / `Csak AP (Hotspot)` / `Helyi WiFi (STA)`.
   - Local WiFi (STA) config: `Keresés / Scan` dropdown + SSID input + Password input.
   - Hotspot (AP) config: Fixed SSID `OpenScope-2C53T` (shown read-only) + configurable AP Password.
   - `Mentés és alkalmazás` button (with clear reconnect notice if switching networks).

---

## 6. Verification Strategy

1. **2C53T Firmware Host Tests:** Pure-C `test_pclink_proto.c` verifying `0x60..0x63` encode/decode, `ESP_STATE_MAX_LEN` budget (`dropped == 0`), heartbeat expiry, and existing 389+ checks still passing.
2. **PC-Link Parity Tests:** `pytest` suite (`test_protocol_ext.py` + full 25+ tests) + `ruff check` passing with zero regressions.
3. **ESP32-S3 Host Unit Tests:** Pure-C codec & WiFi sync state machine unit tests compiled and run with native `gcc` on Linux (zero hardware needed to verify protocol parsing, checksum resync, mode-sync conflict resolution, and binary WS framing).
4. **ESP32-S3 Firmware Build:** Clean `pio run` for `esp32-s3-devkitc-1` (zero warnings in project code) + flash size check.
5. **Live Hardware Bench Verification (with user's DevKitC-1 + 2C53T + Phone):**
   - Flash updated 2C53T firmware and ESP32-S3 firmware.
   - Plug DevKitC-1 into 2C53T USB-C, confirm USB enumeration & `2C53T OK`.
   - Connect phone to `OpenScope-2C53T` AP → verify Captive Portal / `http://192.168.4.1`, live Scope + Big DMM + Min/Max reset + controls.
   - Enter local WiFi credentials in WebUI → toggle `AP ↔ STA ↔ Auto` from the **2C53T `Settings → WiFi Bridge` menu** → verify IP address updates live on the 2C53T LCD and phone opens the UI over local WiFi.
   - Unplug USB-C and verify 2C53T drops to `No Bridge` cleanly and laptop PC-Link still works normally.

---

## 7. Left to the Builder

- Exact C file decomposition and FreeRTOS task stack sizes/priorities inside `esp32_bridge/main/`.
- Exact choice between writing a minimal ~250-line direct `usb_host.h` CDC-ACM driver vs pulling `espressif/usb_host_cdc_acm` via `idf_component.yml` (prefer whichever builds cleanly offline/reliably with the installed ESP-IDF v5.5.2 in PlatformIO).
- Exact captive-portal HTTP probe URL redirects (`/generate_204`, `/hotspot-detect.html`, `/connecttest.txt`) and DevKitC-1 LED GPIO handling (note: DevKitC-1 v1.0 uses GPIO48, v1.1 uses GPIO38 for WS2812 — keep LED support safe/optional).
- Exact CSS styling, touch target sizes (≥44 px), and gzip build helper script for the embedded mobile UI.

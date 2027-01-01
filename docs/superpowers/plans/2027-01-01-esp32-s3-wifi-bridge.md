# OpenScope-2C53T ESP32-S3 Portable WiFi Bridge Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build an external, plug-and-play ESP32-S3-DevKitC-1 USB-OTG Host WiFi bridge with a lean automotive mobile Web UI (Big DMM + Live 2-Ch Scope + WiFi setup) and a matching `Settings → WiFi Bridge` menu on the FNIRSI 2C53T custom firmware.

**Architecture:** The FNIRSI 2C53T (`repo/firmware/`) adds 4 backwards-compatible `esp_comm` TLV keys (`0x60..0x63`, 15 B total) and a `Settings → WiFi Bridge` LCD sub-menu (`settings_depth = 7`). The ESP32-S3 (`OpenScope-2C53T-PCLink/esp32_bridge/`, PlatformIO + ESP-IDF v5.5.2) splits work across two cores: Core 1 runs native USB-OTG Host CDC-ACM (`0x2E3C:0x5740`) + `esp_comm` polling/sync, while Core 0 runs the WiFi Manager (`Auto`/`AP`/`STA` + NVS + GPIO0 failsafe), Captive Portal DNS, mDNS, and `esp_http_server` serving a single gzipped HTML5/Canvas/WebSocket mobile app embedded in flash.

**Tech Stack:** C (AT32F403A FreeRTOS firmware via `arm-none-eabi-gcc`), C (ESP32-S3 ESP-IDF v5.5.2 via PlatformIO `~/.platformio/penv/bin/pio`), Python 3 (PC-Link `protocol_ext.py` + gzip web asset packer + pytest), Vanilla HTML5/CSS/JS (zero-build mobile UI).

**Spec:** [2027-01-01-esp32-s3-wifi-bridge-design.md](../specs/2027-01-01-esp32-s3-wifi-bridge-design.md)

## Global Constraints

- **Target ESP32 board:** `esp32-s3-devkitc-1`, `framework = espidf` (locally installed ESP-IDF v5.5.2 in `~/.platformio`). No ESP32-C5/C3.
- **Zero 2C53T hardware modification:** External USB-C CDC ACM (`VID=0x2E3C`, `PID=0x5740`), must issue `CDC_SET_LINE_CODING` (115200 8N1) and `CDC_SET_CONTROL_LINE_STATE` (`wValue=0x0003`, DTR=1, RTS=1) and survive soft USB reconnects (`issue #39`).
- **2C53T hardware integrity:** Keep full 12-function isolated DMM, keep `STATE` within `ESP_STATE_MAX_LEN = 320` (`dropped == 0`), preserve laptop PC-Link compatibility, and use `ADC_RAIL_LO = 3` / `ADC_RAIL_HI = 227` for clip detection.
- **WiFi policy:** Fixed AP SSID `OpenScope-2C53T`, default WPA2 AP password `openscope` (`192.168.4.1`), modes `0=Auto` (10 s STA timeout → AP fallback), `1=AP`, `2=STA`; 2C53T bridge heartbeat timeout = `12000 ms` (ESP32 sends heartbeat every `5000 ms`).
- **Git identity:** `OpenScope-2C53T-PCLink` uses local author `BockTomi <bocktomi@gmail.com>` (do not push unless explicitly requested). Never touch `backups/2c53t-calibration-*.bin`.
- **Quality gates:** Native C host tests (`make test-pclink-proto`, `gcc` ESP32 host tests), `pytest`, `ruff check`, `pio run`, and `graphify update .` at the end.

## Review Focus

1. **`STATE` TLV buffer overflow (`ESP_STATE_MAX_LEN = 320`):** Encoding all existing keys plus `0x60..0x63` must never drop a key (`w->dropped == 0`). → Pinned in Task 1 (`test_pclink_proto.c`).
2. **Bridge heartbeat expiry & mode-sync convergence (no ping-pong):** Unplugging ESP32-S3 or switching to laptop PC-Link must expire `wifi_bridge_alive()` after `12000 ms`; concurrent/alternating mode edits from 2C53T menu vs phone WebUI must converge cleanly without oscillation. → Pinned in Task 1 (`test_pclink_proto.c`) and Task 3 (`test_bridge_host.c`).
3. **Interleaved ASCII shell noise & stray `0xAA` bytes on 2C53T CDC stream:** ESP32-S3 `esp_comm_host` decoder must resync cleanly after stray `0xAA` or bad checksums without losing subsequent frames or overflowing `MAX_RX_PAYLOAD`. → Pinned in Task 3 (`test_bridge_host.c`).
4. **Invalid / partial WiFi config writes (`POST /api/wifi`):** Short WPA2 AP passwords (1..7 chars) must be rejected; empty password fields must preserve existing saved NVS passwords; `GET /api/wifi` must never expose cleartext passwords. → Pinned in Task 3 (`test_bridge_host.c` config validation tests) and enforced in Task 5 & 7.
5. **Mobile UI ADC rail clipping (`3` / `227`), `x10` probe scaling & passive initial load:** Opening the mobile UI while 2C53T is in `Settings` must not send `CMD_SET_MODE`; `Scope + Dual DMM` must preserve hardware mode when tapping `DMM`; raw samples `<= 3` or `>= 227` must trigger clip warning. → Pinned in Task 6 (`test_mobile_ui_logic.mjs`).

---

## File Map

**2C53T Firmware (`/home/tomi/antigravity/Fnirsi/repo/firmware/`):**
- Modify: `src/drivers/esp_comm.h` — add `ESP_KEY_WIFI_MODE (0x60)`, `ESP_KEY_WIFI_STATE (0x61)`, `ESP_KEY_WIFI_IP (0x62)`, `ESP_KEY_WIFI_CLIENTS (0x63)` + enum constants.
- Modify: `src/drivers/esp_comm.c` — register `0x60..0x63` in `key_table[]` under `#ifdef FEATURE_PCLINK`.
- Modify: `src/ui/ui.h` — declare `wifi_bridge_state_t`, `wifi_bridge_*` helpers, `SETTINGS_ITEM_COUNT` (`13` under `FEATURE_PCLINK`).
- Modify: `src/main.c` — define `wifi_bridge` RAM state & `wifi_bridge_alive(uint32_t now_ms)` / `wifi_bridge_step_mode(int dir)`.
- Modify: `src/tasks/remote_ops.c` — encode `0x60..0x63` in `build_state()`, handle writes + heartbeat timestamp in `apply_param()`.
- Modify: `src/ui/settings_ui.c` — add `"WiFi Bridge"` top-level item (index 12) + `draw_settings_wifi()` (`settings_depth = 7`).
- Modify: `src/tasks/input_handler.c` — handle `OK`/`LEFT`/`RIGHT` for `"WiFi Bridge"` (`settings_depth = 7`).
- Modify: `src/ui/status_bar.c` — render compact `WiFi` indicator on non-scope screens when bridge is alive & active.
- Modify: `tests/test_pclink_proto.c` — add unit tests for `0x60..0x63`, buffer headroom, and heartbeat timeout.

**PC-Link Parity (`/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/`):**
- Modify: `openscope_pclink/protocol_ext.py` — add `0x60..0x63` to `KEY_SPECS` + `WIFI_MODE_NAMES` / `WIFI_STATE_NAMES`.
- Modify: `tests/test_protocol_ext.py` — test parsing/encoding `0x60..0x63`.
- Update: `firmware_bin/openscope-2c53t-{ownfpga,coldtrace}-meter-pclink.bin`, `firmware_bin/SHA256SUMS.txt`, `firmware_patch/openscope-pclink-unified.patch`.

**ESP32-S3 Bridge (`/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/`):**
- Create: `platformio.ini`, `CMakeLists.txt`, `sdkconfig.defaults`, `main/CMakeLists.txt` — PlatformIO ESP-IDF v5.5.2 project for `esp32-s3-devkitc-1`.
- Create: `main/esp_comm_host.h`, `main/esp_comm_host.c` — pure-C `esp_comm` frame encoder, streaming resync decoder, and `STATUS` / `STATE` / `METER` / `WAVEFORM` parsers.
- Create: `main/bridge_sync.h`, `main/bridge_sync.c` — pure-C 2C53T ↔ ESP32-S3 WiFi mode sync state machine + WiFi config validator (testable on Linux host).
- Create: `tests/test_bridge_host.c` — native Linux `gcc` unit test suite for `esp_comm_host` and `bridge_sync`.
- Create: `main/usb_cdc_host.h`, `main/usb_cdc_host.c` — ESP-IDF `usb_host.h` CDC-ACM driver for `0x2E3C:0x5740` (DTR/RTS, 115200 8N1, hotplug/re-enum).
- Create: `main/scope_poller.h`, `main/scope_poller.c` — Core 1 polling & command-queue task + thread-safe snapshot cache & WS broadcast hook.
- Create: `main/wifi_mgr.h`, `main/wifi_mgr.c` — NVS storage, `Auto`/`AP`/`STA` state machine, AP scan, GPIO0 `BOOT` button failsafe, mDNS.
- Create: `main/captive_dns.h`, `main/captive_dns.c` — lightweight UDP port 53 captive portal DNS responder active in AP/AP-Fallback mode.
- Create: `web/index.html`, `web/logic.mjs`, `tools/build_web.py`, `tests/test_mobile_ui_logic.mjs` — mobile-first HU/EN Web UI (Big DMM + Live 2-Ch Scope + WiFi setup), Node unit test for UI scaling/mode rules, and gzip packer producing `main/web_index.html.gz`.
- Create: `main/web_server.h`, `main/web_server.c` — `esp_http_server` HTTP + WebSocket (`/ws`, `/api/wifi`, `/api/wifi/scan`, captive portal redirects).
- Create: `main/main.c` — wires NVS, WiFi Manager, Captive DNS, Web Server (Core 0), USB CDC Host, and Scope Poller (Core 1).
- Create: `README.md` — flashing, DevKitC-1 wiring/VBUS guide, and usage instructions.

---

### Task 1: 2C53T `esp_comm` WiFi Bridge Keys (`0x60..0x63`), Heartbeat Logic & PC-Link Parity

**Files:**
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/drivers/esp_comm.h:385-396`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/drivers/esp_comm.c:840-852`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/ui/ui.h:125-136`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/main.c` (near `dual_dmm_enabled`)
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/tasks/remote_ops.c:250-270,560-574`
- Test: `/home/tomi/antigravity/Fnirsi/repo/firmware/tests/test_pclink_proto.c`
- Modify: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/openscope_pclink/protocol_ext.py:103-145`
- Test: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/tests/test_protocol_ext.py`

**Interfaces:**
- Produces (2C53T C firmware):
  - `ESP_KEY_WIFI_MODE (0x60, u8 RW)`, `ESP_KEY_WIFI_STATE (0x61, u8 RW)`, `ESP_KEY_WIFI_IP (0x62, u32 RW)`, `ESP_KEY_WIFI_CLIENTS (0x63, u8 RW)`
  - Enums `ESP_WIFI_MODE_AUTO=0`, `ESP_WIFI_MODE_AP=1`, `ESP_WIFI_MODE_STA=2`; `ESP_WIFI_ST_OFF=0`, `ESP_WIFI_ST_AP=1`, `ESP_WIFI_ST_CONNECTING=2`, `ESP_WIFI_ST_STA=3`, `ESP_WIFI_ST_AP_FALLBACK=4`, `ESP_WIFI_ST_ERROR=5`
  - `typedef struct { uint8_t mode; uint8_t state; uint32_t ip_le; uint8_t clients; uint32_t last_hb_ms; bool seen; } wifi_bridge_state_t;`
  - `extern volatile wifi_bridge_state_t wifi_bridge;`
  - `bool wifi_bridge_alive(uint32_t now_ms);` (returns `wifi_bridge.seen && (uint32_t)(now_ms - wifi_bridge.last_hb_ms) <= 12000u`)
  - `void wifi_bridge_step_mode(int dir);` (cycles `0..2` mod 3)
- Produces (Python `protocol_ext.py`):
  - `KEY_SPECS[0x60..0x63]`, `WIFI_MODE_NAMES`, `WIFI_STATE_NAMES`

- [ ] **Step 1: Write failing tests in `repo/firmware/tests/test_pclink_proto.c` and `OpenScope-2C53T-PCLink/tests/test_protocol_ext.py`**

Add tests asserting:
1. `esp_comm_key_info()` reports `ESP_KEY_WIFI_MODE` (`0x60`, u8 RW), `ESP_KEY_WIFI_STATE` (`0x61`, u8 RW), `ESP_KEY_WIFI_IP` (`0x62`, u32 RW), `ESP_KEY_WIFI_CLIENTS` (`0x63`, u8 RW).
2. `CMD_SET_PARAM` accepts valid values for `0x60..0x63` (including `ip = 0x0104A8C0u` for `192.168.4.1`) and returns `ESP_RSP_STATE` with `w.dropped == 0` when all ~52 keys are encoded simultaneously (`len <= ESP_STATE_MAX_LEN`).
3. `CMD_SET_PARAM` rejects out-of-range `wifi_mode` (`3`) or `wifi_state` (`6`) with `NAK BAD_ARG` in `remote_ops` (verified via pure helper check or mock).
4. Python `test_protocol_ext.py`: `parse_state()` decodes `wifi_mode`, `wifi_state`, `wifi_ip`, `wifi_clients`, and `encode_set_param("wifi_ip", 0x0104A8C0)` produces `b"\x62\xc0\xa8\x04\x01"`.

- [ ] **Step 2: Run tests to verify they fail**

Run:
```bash
make -C /home/tomi/antigravity/Fnirsi/repo/firmware test-pclink-proto
/home/tomi/antigravity/Fnirsi/.venv/bin/pytest /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/tests/test_protocol_ext.py -v
```
Expected: FAIL (`ESP_KEY_WIFI_MODE` undeclared; `wifi_ip` unknown key).

- [ ] **Step 3: Implement `0x60..0x63` in `esp_comm.h`, `esp_comm.c`, `ui.h`, `main.c`, `remote_ops.c`, and `protocol_ext.py`**

- In `esp_comm.h`: define `ESP_KEY_WIFI_MODE` (`0x60`) .. `ESP_KEY_WIFI_CLIENTS` (`0x63`) and `ESP_WIFI_MODE_*` / `ESP_WIFI_ST_*` constants plus `#define ESP_WIFI_HB_TIMEOUT_MS 12000u`.
- In `esp_comm.c`: add the 4 entries to `key_table[]` under `#ifdef FEATURE_PCLINK`.
- In `ui.h` & `main.c`: declare/define `wifi_bridge`, `wifi_bridge_alive(uint32_t now_ms)` (handles 32-bit tick wrap safely with unsigned subtraction), and `wifi_bridge_step_mode(int dir)`.
- In `remote_ops.c`:
  - `build_state()`: emit `ESP_KEY_WIFI_MODE`, `ESP_KEY_WIFI_STATE` (`wifi_bridge_alive(now_ms()) ? wifi_bridge.state : ESP_WIFI_ST_OFF`), `ESP_KEY_WIFI_IP` (`alive ? wifi_bridge.ip_le : 0`), `ESP_KEY_WIFI_CLIENTS` (`alive ? wifi_bridge.clients : 0`).
  - `apply_param()`: validate `WIFI_MODE` (`0..2`), `WIFI_STATE` (`0..5`, updates `last_hb_ms = now_ms()` and `seen = true`), `WIFI_IP` (any `u32`, updates `last_hb_ms = now_ms()` and `seen = true`), `WIFI_CLIENTS` (`0..255`). Note: `WIFI_STATE`/`WIFI_IP`/`WIFI_CLIENTS` writes do NOT need to trigger flash persistence (skip `settings_store_note_change` when key is `0x60..0x63` so periodic 5 s heartbeats never cause flash wear!).
- In `protocol_ext.py`: add `0x60..0x63` to `KEY_SPECS` and define `WIFI_MODE_NAMES`, `WIFI_STATE_NAMES`.

- [ ] **Step 4: Run tests to verify they pass**

Run:
```bash
make -C /home/tomi/antigravity/Fnirsi/repo/firmware test-pclink-proto test-remote-proto
/home/tomi/antigravity/Fnirsi/.venv/bin/pytest /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/tests/test_protocol_ext.py -v
/home/tomi/antigravity/Fnirsi/.venv/bin/ruff check /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/openscope_pclink/protocol_ext.py /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/tests/test_protocol_ext.py
```
Expected: All C checks PASS, all pytest PASS, `ruff` 0 errors.

---

### Task 2: 2C53T `Settings → WiFi Bridge` LCD Sub-Menu, Status Badge & Firmware Builds

**Files:**
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/ui/ui.h:125-138`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/ui/settings_ui.c:23-38,144-160,253-265`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/tasks/input_handler.c:164-266,1290-1370`
- Modify: `/home/tomi/antigravity/Fnirsi/repo/firmware/src/ui/status_bar.c:146-180`
- Update: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_bin/openscope-2c53t-{ownfpga,coldtrace}-meter-pclink.bin`
- Update: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_bin/SHA256SUMS.txt`
- Update: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_patch/openscope-pclink-unified.patch`

**Interfaces:**
- Consumes: `wifi_bridge`, `wifi_bridge_alive(uint32_t now_ms)`, `wifi_bridge_step_mode(int dir)` from Task 1.
- Produces:
  - Top-level Settings item index 12 (`"WiFi Bridge"`, value `">"`) opening `settings_depth = 7` under `#ifdef FEATURE_PCLINK`.
  - `draw_settings_wifi()` rendering Mode (`Auto` / `AP Only` / `Local WiFi`), live Status (`AP Ready` / `Connecting` / `Connected` / `AP Fallback` / `STA Error` / `No Bridge`), formatted IPv4 (`http://a.b.c.d` or `--`), Clients count, fixed AP hint `AP: OpenScope-2C53T`, and footer `L/R: Mode  MENU: Back`.
  - Compact `WiFi` indicator in `draw_status_bar()` on non-scope modes (`current_mode != MODE_OSCILLOSCOPE`) when `wifi_bridge_alive()` and state is AP/STA/AP Fallback.

- [ ] **Step 1: Implement `settings_depth = 7` (`draw_settings_wifi`) and button handling**

- In `ui.h`: set `#ifdef FEATURE_PCLINK #define SETTINGS_ITEM_COUNT 13 #else #define SETTINGS_ITEM_COUNT 12 #endif`.
- In `settings_ui.c`: append `"WiFi Bridge"` at index 12 under `#ifdef FEATURE_PCLINK`, set value `">"` for `i == 12`, implement `draw_settings_wifi()`, and dispatch `case 7: draw_settings_wifi(); break;` in `draw_settings_screen()`.
- In `input_handler.c`:
  - `settings_depth == 0`, `case 12:` enters `settings_depth = 7; settings_sub_selected = 0;`.
  - `settings_depth == 7`: `OK` / `RIGHT` calls `wifi_bridge_step_mode(+1)`, `LEFT` calls `wifi_bridge_step_mode(-1)` (and redraws settings); `MENU` already exits `settings_depth > 0` back to `0`.
  - Also wire `case 4: osc_settings_adjust(1); break;` in `settings_depth == 1` (`OK` on `Dual DMM` toggles it cleanly).
- In `status_bar.c`: on `current_mode != MODE_OSCILLOSCOPE`, when `wifi_bridge_alive(now_ms)` and `wifi_bridge.state` is `AP` / `STA` / `AP_FALLBACK`, draw a small `"WiFi"` pill to the left of the GEN badge (`x = 166`, `w = 30`).

- [ ] **Step 2: Compile both 2C53T firmware images and run all C host tests**

Run:
```bash
make -C /home/tomi/antigravity/Fnirsi/repo/firmware test-pclink-proto test-remote-proto
make -C /home/tomi/antigravity/Fnirsi/repo/firmware guest-ownfpga-meter-pclink
cp /home/tomi/antigravity/Fnirsi/repo/firmware/build/firmware.bin /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_bin/openscope-2c53t-ownfpga-meter-pclink.bin
cp /home/tomi/antigravity/Fnirsi/repo/firmware/build/firmware.bin /home/tomi/antigravity/Fnirsi/builds/openscope-2c53t-ownfpga-meter-pclink.bin
make -C /home/tomi/antigravity/Fnirsi/repo/firmware guest-coldtrace-meter-pclink
cp /home/tomi/antigravity/Fnirsi/repo/firmware/build/firmware.bin /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_bin/openscope-2c53t-coldtrace-meter-pclink.bin
cp /home/tomi/antigravity/Fnirsi/repo/firmware/build/firmware.bin /home/tomi/antigravity/Fnirsi/builds/openscope-2c53t-coldtrace-meter-pclink.bin
```
Expected: Both images compile cleanly with zero warnings/errors and fit within flash/RAM budgets.

- [ ] **Step 3: Refresh SHA256SUMS and unified patch**

Run:
```bash
cd /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_bin && sha256sum openscope-2c53t-*.bin > SHA256SUMS.txt
git -C /home/tomi/antigravity/Fnirsi/repo diff -- firmware/ > /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_patch/openscope-pclink-unified.patch
cp /home/tomi/antigravity/Fnirsi/repo/firmware/tests/test_pclink_proto.c /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/firmware_patch/test_pclink_proto.c
```

---

### Task 3: ESP32-S3 Project Scaffold & Pure-C `esp_comm_host` + `bridge_sync` (TDD on Linux)

**Files:**
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/platformio.ini`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/CMakeLists.txt`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/sdkconfig.defaults`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/CMakeLists.txt`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/esp_comm_host.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/esp_comm_host.c`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/bridge_sync.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/bridge_sync.c`
- Test: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_bridge_host.c`

**Interfaces:**
- Produces (`esp_comm_host.h`):
  - `size_t ech_encode_frame(uint8_t cmd, const uint8_t *payload, uint16_t len, uint8_t *out, size_t out_cap);`
  - `void ech_decoder_init(ech_decoder_t *dec);`
  - `bool ech_decoder_feed(ech_decoder_t *dec, uint8_t byte, ech_frame_t *out_frame);` (resyncs on stray `0xAA` or bad checksum; caps payload at `ECH_MAX_RX_PAYLOAD = 2048`)
  - `bool ech_parse_status(const uint8_t *p, uint16_t len, ech_status_t *out);`
  - `bool ech_parse_state(const uint8_t *p, uint16_t len, ech_state_t *out);` (decodes all Scope/DMM/WiFi keys into typed struct + `has_wifi_keys` bool)
  - `bool ech_parse_meter(const uint8_t *p, uint16_t len, ech_meter_t *out);`
  - `bool ech_parse_waveform(const uint8_t *p, uint16_t len, ech_waveform_t *out);` (refuses `SYNTHETIC` or `frame_id == 0`)
  - `size_t ech_encode_set_param_u8/i16/i32/u32/f32(...)`
- Produces (`bridge_sync.h`):
  - `void bridge_sync_init(bridge_sync_t *s, uint8_t initial_mode);`
  - `void bridge_sync_on_usb_connect(bridge_sync_t *s, bool scope_has_wifi_keys);`
  - `bridge_sync_action_t bridge_sync_on_scope_state(bridge_sync_t *s, uint8_t scope_wifi_mode, uint32_t now_ms);` (returns whether ESP32 must adopt new mode from 2C53T and/or push WiFi status/heartbeat)
  - `void bridge_sync_on_local_mode_change(bridge_sync_t *s, uint8_t new_mode);` (sets push-pending so ESP32 pushes to 2C53T without echoing back as a scope change)
  - `void bridge_sync_on_wifi_status_change(bridge_sync_t *s, uint8_t wifi_state, uint32_t ip_le, uint8_t clients);`
  - `bool wifi_cfg_validate_update(const wifi_cfg_t *cur, const wifi_cfg_update_t *req, wifi_cfg_t *out, char *err_buf, size_t err_cap);` (rejects 1..7 char AP password, preserves existing passwords on empty input, validates mode `0..2`, trims/bounds SSID ≤32 & pass ≤63).

- [ ] **Step 1: Write failing host test `esp32_bridge/tests/test_bridge_host.c`**

Cover:
1. Frame round-trip encode/decode + XOR checksum verification.
2. Stray `0xAA` noise bytes and corrupted checksum resync without losing the next valid frame (Review Focus #3).
3. `ech_parse_state()` with `0x60..0x63` present (`has_wifi_keys == true`) vs absent (`has_wifi_keys == false`, legacy firmware graceful fallback).
4. `ech_parse_meter()` & `ech_parse_waveform()` (including rejecting `SYNTHETIC` flag).
5. `bridge_sync` state machine: attach push, 2C53T menu mode change adoption, WebUI mode change push (zero ping-pong!), 5 s periodic heartbeat trigger, and graceful no-op when `scope_has_wifi_keys == false` (Review Focus #2).
6. `wifi_cfg_validate_update()`: rejects 3-char AP password, preserves saved STA/AP passwords when update sends empty string, updates cleanly when non-empty (Review Focus #4).

- [ ] **Step 2: Run native `gcc` test to verify it fails**

Run:
```bash
gcc -Wall -Wextra -Werror -std=c11 -I/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_bridge_host.c -o /tmp/test_bridge_host
```
Expected: FAIL (headers/sources do not exist yet).

- [ ] **Step 3: Create PlatformIO scaffold (`platformio.ini`, `CMakeLists.txt`, `sdkconfig.defaults`, `main/CMakeLists.txt`) and implement `esp_comm_host.h/.c` and `bridge_sync.h/.c`**

Configure `sdkconfig.defaults`:
- `CONFIG_HTTPD_WS_SUPPORT=y`
- `CONFIG_HTTPD_MAX_REQ_HDR_LEN=1024`
- `CONFIG_ESP_MAIN_TASK_STACK_SIZE=6144`
- `CONFIG_USB_HOST_CONTROL_TRANSFER_MAX_SIZE=512`
- `CONFIG_LWIP_MAX_SOCKETS=10`

- [ ] **Step 4: Compile and run `test_bridge_host`**

Run:
```bash
gcc -Wall -Wextra -Werror -std=c11 -I/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main \
  /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/esp_comm_host.c \
  /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/bridge_sync.c \
  /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_bridge_host.c \
  -o /tmp/test_bridge_host && /tmp/test_bridge_host
```
Expected: 100% PASS, 0 warnings.

---

### Task 4: ESP32-S3 Native USB-OTG Host CDC-ACM Driver & Core-1 Scope Poller

**Files:**
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/usb_cdc_host.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/usb_cdc_host.c`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/scope_poller.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/scope_poller.c`

**Interfaces:**
- Consumes: `esp_comm_host.h`, `bridge_sync.h` (Task 3), ESP-IDF `usb/usb_host.h`.
- Produces (`usb_cdc_host.h`):
  - `typedef void (*usb_cdc_rx_cb_t)(const uint8_t *data, size_t len, void *ctx);`
  - `typedef void (*usb_cdc_conn_cb_t)(bool connected, void *ctx);`
  - `esp_err_t usb_cdc_host_start(usb_cdc_rx_cb_t rx_cb, usb_cdc_conn_cb_t conn_cb, void *ctx);`
  - `esp_err_t usb_cdc_host_write(const uint8_t *data, size_t len, uint32_t timeout_ms);`
  - `bool usb_cdc_host_is_connected(void);`
- Produces (`scope_poller.h`):
  - `typedef void (*scope_on_json_cb_t)(const char *json, size_t len);`
  - `typedef void (*scope_on_wave_cb_t)(const uint8_t *bin, size_t len);`
  - `typedef void (*scope_on_mode_req_cb_t)(uint8_t new_wifi_mode);`
  - `esp_err_t scope_poller_start(const scope_poller_cfg_t *cfg);`
  - `void scope_poller_set_ws_clients(uint8_t count);`
  - `void scope_poller_notify_wifi(uint8_t mode, uint8_t state, uint32_t ip_le, uint8_t clients, bool mode_changed_locally);`
  - `bool scope_poller_enqueue_cmd(const scope_cmd_t *cmd);` (`SET_PARAM`, `SET_MODE`, `BUTTON`, `ACTION`)
  - `void scope_poller_get_snapshot_json(char *buf, size_t cap);`

- [ ] **Step 1: Implement `usb_cdc_host.h/.c` using native ESP-IDF `usb/usb_host.h`**

Key requirements:
- Install USB Host Library (`usb_host_install`) and run daemon task pinned to **Core 1** handling `usb_host_lib_handle_events`.
- Client task pinned to **Core 1**: on `USB_HOST_CLIENT_EVENT_NEW_DEV`, open device, verify `idVendor == 0x2E3C && idProduct == 0x5740` (Artery AT32 VCP), parse configuration descriptor to discover CDC Comm interface (`bInterfaceClass == 0x02`) and CDC Data interface (`bInterfaceClass == 0x0A`) + Bulk IN/OUT endpoint addresses & `wMaxPacketSize`.
- Claim both interfaces, issue blocking EP0 control transfers:
  1. `CDC_SET_LINE_CODING` (`bmRequestType=0x21, bRequest=0x20`, `115200 8N1`).
  2. `CDC_SET_CONTROL_LINE_STATE` (`bmRequestType=0x21, bRequest=0x22, wValue=0x0003`, DTR=1, RTS=1).
- Submit continuous asynchronous Bulk IN transfer(s) feeding `rx_cb`; serialize Bulk OUT writes via mutex + semaphore with `timeout_ms`.
- On `USB_HOST_CLIENT_EVENT_DEV_GONE`, halt/flush endpoints, release interfaces, close device, fire `conn_cb(false)`, and stay ready for immediate re-enumeration (handles 2C53T CDC self-heal `issue #39` and replug).

- [ ] **Step 2: Implement `scope_poller.h/.c` (Core 1 protocol loop)**

- Uses FreeRTOS `StreamBufferHandle_t` for CDC RX bytes → `ech_decoder_feed()`.
- Serialized request/response helper (`request_frame(cmd, payload, plen, expect_cmd, timeout_ms)`) with clean timeout handling.
- Mode-driven polling (per Spec §5.3):
  - Processes queued commands (`SET_PARAM`, `SET_MODE`, `BUTTON`, `ACTION`) with highest priority.
  - Polls `CMD_GET_STATUS` once on connect (captures `fw_version`, `battery_pct`, `battery_mv`), then `CMD_GET_STATE` every 1000 ms (or immediately after writes).
  - Drives `bridge_sync_on_scope_state()` → calls `on_mode_req_cb` if 2C53T menu toggled mode, and pushes `WIFI_MODE`/`WIFI_STATE`/`WIFI_IP`/`WIFI_CLIENTS` on change + every 5000 ms heartbeat.
  - When `ws_clients > 0`:
    - `mode == 0 (Scope)`: fetch `CMD_GET_WAVEFORM(CH1|CH2)` whenever `frame_gen` changes (rate-limited to ~18 FPS max) and emit compact binary WS frame `[0x57 'W'][ch][flags][tb][vdiv][u16 count][u16 skip][u32 rate][u32 uv_per_div][u16 cpd][f32 zero][u8 probe][raw samples...]`; if `dual_dmm == 1`, also poll `CMD_GET_METER` every 125 ms.
    - `mode == 1 (Meter)`: poll `CMD_GET_METER` every 125 ms.
    - `mode == 2/3 (SigGen/Settings)`: poll `CMD_GET_STATE` at 1 Hz only.

- [ ] **Step 3: Compile-check Task 4 files cleanly**

Verified via full `pio run` in Task 7 (or syntax-check against IDF headers immediately after Task 5).

---

### Task 5: ESP32-S3 WiFi Manager (`Auto`/`AP`/`STA`, NVS, GPIO0 Failsafe, Captive DNS & mDNS)

**Files:**
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/wifi_mgr.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/wifi_mgr.c`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/captive_dns.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/captive_dns.c`

**Interfaces:**
- Consumes: `bridge_sync.h` (`wifi_cfg_t`, `wifi_cfg_validate_update`).
- Produces (`wifi_mgr.h`):
  - `typedef void (*wifi_mgr_status_cb_t)(uint8_t mode, uint8_t state, uint32_t ip_le, bool from_local_change);`
  - `esp_err_t wifi_mgr_start(wifi_mgr_status_cb_t cb);`
  - `void wifi_mgr_set_mode(uint8_t mode, bool from_scope_menu);`
  - `bool wifi_mgr_apply_config(const wifi_cfg_update_t *req, char *err_buf, size_t err_cap);`
  - `void wifi_mgr_get_public_info(wifi_public_info_t *out);` (no cleartext passwords! Returns `mode`, `state`, `ip_str`, `ap_ssid="OpenScope-2C53T"`, `sta_ssid`, `has_sta_pass`, `has_ap_pass`, `rssi`)
  - `size_t wifi_mgr_scan_json(char *buf, size_t cap);` (scans nearby APs in `APSTA` mode so phone does not drop AP connection during scan!)
- Produces (`captive_dns.h`):
  - `void captive_dns_set_enabled(bool enabled);` (starts/enables UDP 53 wildcard responder returning `192.168.4.1` only when AP is active)

- [ ] **Step 1: Implement `captive_dns.h/.c`**

Lightweight Core-0 FreeRTOS task bound to UDP port 53 responding to standard A-record DNS queries with `192.168.4.1` (`TTL = 60`) whenever `enabled == true`.

- [ ] **Step 2: Implement `wifi_mgr.h/.c`**

Key behavior:
- Loads `wifi_cfg_t` from NVS namespace `"os_wifi"` (defaults: `mode = AUTO`, `ap_pass = "openscope"`, `sta_ssid = ""`, `sta_pass = ""`).
- Always keeps fixed AP SSID `"OpenScope-2C53T"`, AP IP `192.168.4.1`.
- Implements exact state machine from Spec §5.3:
  - `AUTO`: if `sta_ssid` non-empty, try STA for `10000 ms` (`WIFI_ST_CONNECTING`) → on IP (`WIFI_ST_STA`), on timeout/disconnect fall back to AP (`WIFI_ST_AP_FALLBACK`, captive DNS ON). If `sta_ssid` empty → immediate AP (`WIFI_ST_AP`).
  - `AP`: immediate `OpenScope-2C53T` AP (`WIFI_ST_AP`, captive DNS ON).
  - `STA`: connect to `sta_ssid`; if missing/failed → `WIFI_ST_ERROR` and retry every `15000 ms`.
- **WiFi Scan without dropping phone:** switches temporarily to `WIFI_MODE_APSTA` if currently `WIFI_MODE_AP`, runs blocking scan, deduplicates/sorts top 15 SSIDs by RSSI into JSON.
- **GPIO0 `BOOT` button monitor task** (50 ms poll):
  - Short press (`50 ms .. 1500 ms`): toggle `AP ↔ AUTO`.
  - Long press (`>= 5000 ms`): reset `mode = AP`, `ap_pass = "openscope"` in NVS, apply immediately.
- Starts `mdns` hostname `"openscope"` when STA gets IP (if `mdns` component available, otherwise cleanly guarded).

---

### Task 6: Lightweight Mobile Web UI (DMM Cranking Min/Max + Live 2-Ch Scope + WiFi Config) & Gzip Packer

**Files:**
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/web/logic.mjs`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/web/index.html`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tools/build_web.py`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_mobile_ui_logic.mjs`
- Generate: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/web_index.html.gz`

**Interfaces:**
- Consumes: Binary waveform WS frame format from Task 4 and JSON `/ws` + `/api/wifi` + `/api/wifi/scan` contract from Tasks 4, 5, 7.
- Produces:
  - `web/logic.mjs` pure helpers (shared between Node unit tests and inlined into `index.html` by `build_web.py`):
    - `ADC_RAIL_LO = 3`, `ADC_RAIL_HI = 227`
    - `scaleWaveform(rawBytes, { uvPerDiv, countsPerDiv, zeroCount, probeMult, headSkip, sampleRateHz })` → `{ volts, vmin, vmax, vpp, vavg, freqHz, clipped }`
    - `decideTabAction({ currentHwMode, dualDmm, targetTab, isInitialLoad })` → `{ activeTab, sendMode: number | null, showModeBanner: boolean }`
    - `updateMinMax(tracker, reading)` → updated `{ min, max, delta, count }` (ignores invalid/overload/blank classes)
  - `main/web_index.html.gz` (single-file gzipped mobile UI, target `< 20 KB` gzipped).

- [ ] **Step 1: Write failing Node unit test `esp32_bridge/tests/test_mobile_ui_logic.mjs`**

Test (Review Focus #5):
1. `scaleWaveform`: raw sample `227` sets `clipped === true`, raw sample `3` sets `clipped === true`, raw sample `128` sets `clipped === false`; `probeMult = 10` scales volts by `10x` around `zeroCount`.
2. `decideTabAction`:
   - `isInitialLoad: true` in `Settings (3)` → `sendMode === null`, `showModeBanner === true`.
   - `isInitialLoad: false`, `currentHwMode: 0 (Scope)`, `dualDmm: true`, `targetTab: "dmm"` → `sendMode === null` (preserves Scope + Dual DMM!).
   - `isInitialLoad: false`, `currentHwMode: 0 (Scope)`, `dualDmm: false`, `targetTab: "dmm"` → `sendMode === 1 (Meter)`.
   - `isInitialLoad: false`, `currentHwMode: 1 (Meter)`, `targetTab: "scope"` → `sendMode === 0 (Scope)`.
3. `updateMinMax`: tracks cranking drop `12.6 -> 10.2 -> 14.3` (`min=10.2, max=14.3, delta=4.1`), ignores `result_class != 1` (overload/blank).

- [ ] **Step 2: Run Node test to verify it fails**

Run:
```bash
node /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_mobile_ui_logic.mjs
```
Expected: FAIL (`logic.mjs` not found).

- [ ] **Step 3: Implement `web/logic.mjs`, `web/index.html`, and `tools/build_web.py`**

- `web/index.html`: dark high-contrast automotive UI with runtime `HU / EN` switcher, touch targets `>= 44 px`:
  - Top bar: USB status (`2C53T OK` / `USB várakozás`), battery %, WiFi pill, `HU/EN`, tabs (`DMM` | `Szkóp` | `WiFi`).
  - Mode mismatch banner when 2C53T is in `Settings` or `SigGen` with 1-tap `Multiméter` / `Szkóp` buttons.
  - **DMM Tab:** giant responsive value + unit, live `MIN / MAX / Δ` cards + huge `Reset Min/Max` button, quick mode buttons (`DC V`, `AC V`, `Ω`, `Sípoló`, `Dióda`, `DC A`, `mA`, `Cap`, `Temp`), `HOLD`, `REL`, `Dual DMM`.
  - **Scope Tab:** HiDPI HTML5 Canvas (CH1 yellow, CH2 cyan, 10×8 grid, GND arrows, trigger marker, `CLIP!` badge on rail `3/227`), optional live DMM pill when `Dual DMM` active, `Vmin/Vmax/Vpp/Vavg/Freq` strip, controls (`RUN/STOP`, `AUTO`, `Single`, `CH1/CH2` on/off + `V/div` ± + `AC/DC` + `1×/10×`, `Timebase` ±, `Trig` source/edge/mode).
  - **WiFi Tab:** live status card, `Auto / AP / STA` mode selector, `Keresés / Scan` dropdown + local WiFi SSID & password inputs, read-only AP SSID `OpenScope-2C53T` + AP password input, `Mentés és alkalmazás`.
- `tools/build_web.py`: inlines `logic.mjs` (stripping `export `) into `index.html`, verifies JS syntax, and writes gzipped output to `main/web_index.html.gz` (printing raw & gzipped byte sizes).

- [ ] **Step 4: Run Node tests and build `main/web_index.html.gz`**

Run:
```bash
node /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_mobile_ui_logic.mjs
/home/tomi/antigravity/Fnirsi/.venv/bin/python /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tools/build_web.py
/home/tomi/antigravity/Fnirsi/.venv/bin/ruff check /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tools/build_web.py
```
Expected: All Node assertions PASS, `main/web_index.html.gz` generated (`< 25 KB`), `ruff` 0 errors.

---

### Task 7: ESP32-S3 HTTP/WebSocket Server, `main.c`, Full `pio run` Build & Documentation

**Files:**
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/web_server.h`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/web_server.c`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/main/main.c`
- Create: `/home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/README.md`
- Modify: `/home/tomi/antigravity/Fnirsi/Brain/90_Daily_Log.md`
- Modify: `/home/tomi/antigravity/Fnirsi/Brain/30_Modules/PCLink_Cockpit.md`

**Interfaces:**
- Consumes: `scope_poller.h` (Task 4), `wifi_mgr.h` & `captive_dns.h` (Task 5), `web_index.html.gz` (Task 6).
- Produces:
  - `esp_err_t web_server_start(void);`
  - `void web_server_broadcast_text(const char *json, size_t len);` (non-blocking async WS broadcast to up to 3 clients; drops if a client queue is busy so Core 1 never stalls)
  - `void web_server_broadcast_bin(const uint8_t *data, size_t len);`
  - `uint8_t web_server_client_count(void);`

- [ ] **Step 1: Implement `web_server.h/.c` (`esp_http_server` + WebSocket)**

- Serves embedded `_binary_web_index_html_gz_start..end` on `GET /` with `Content-Type: text/html; charset=utf-8` and `Content-Encoding: gzip`.
- Captive portal redirects (`/generate_204`, `/hotspot-detect.html`, `/connecttest.txt`, `/ncsi.txt`, and HTTP 404 wildcard in AP mode) redirect to `http://192.168.4.1/`.
- `GET /api/wifi` → public WiFi info JSON (never exposes passwords).
- `POST /api/wifi` → parses JSON (`mode`, `sta_ssid`, `sta_pass`, `ap_pass`), validates & applies via `wifi_mgr_apply_config()`, returns `200 OK` or `400 Bad Request` with clear error message.
- `GET /api/wifi/scan` → returns `wifi_mgr_scan_json()`.
- `WS /ws` → tracks up to 3 active client FDs, notifies `scope_poller_set_ws_clients(count)`, immediately sends current snapshot JSON on open, and dispatches incoming JSON commands (`set_param`, `set_mode`, `button`, `action`) into `scope_poller_enqueue_cmd()`.

- [ ] **Step 2: Implement `main/main.c` and `esp32_bridge/README.md`**

- `app_main()` initializes NVS, netif/event loop, `captive_dns`, `wifi_mgr`, `web_server`, and `scope_poller` + `usb_cdc_host`, wiring all callbacks cleanly between Core 0 and Core 1.
- `esp32_bridge/README.md`: quick-start flash commands (`pio run -t upload`), DevKitC-1 dual USB-C wiring & VBUS/powerbank note, and 2C53T `Settings → WiFi Bridge` instructions.

- [ ] **Step 3: Build ESP32-S3 firmware with PlatformIO and run ALL verification suites**

Run:
```bash
~/.platformio/penv/bin/pio run -d /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge
make -C /home/tomi/antigravity/Fnirsi/repo/firmware test-pclink-proto test-remote-proto
/home/tomi/antigravity/Fnirsi/.venv/bin/pytest /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/tests/ -v
/home/tomi/antigravity/Fnirsi/.venv/bin/ruff check /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/
node /home/tomi/antigravity/Fnirsi/OpenScope-2C53T-PCLink/esp32_bridge/tests/test_mobile_ui_logic.mjs
/tmp/test_bridge_host
```
Expected: `pio run` builds `.pio/build/esp32-s3-devkitc-1/firmware.bin` cleanly (0 errors), all C tests, pytest, ruff, and Node tests 100% PASS.

- [ ] **Step 4: Update Second Brain (`Brain/`) and refresh Graphify knowledge graph**

- Log full implementation & verification results in `Brain/90_Daily_Log.md` and document the new ESP32-S3 bridge module in `Brain/30_Modules/PCLink_Cockpit.md`.
- Run `graphify update .` in `/home/tomi/antigravity/Fnirsi`.

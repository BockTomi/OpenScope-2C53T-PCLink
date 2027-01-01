/*
 * Native Linux host unit tests for ESP32-S3 WiFi Bridge:
 *  - esp_comm_host (0xAA framing, XOR checksum, stray-0xAA resync, STATE/METER/WAVEFORM codecs)
 *  - bridge_sync (2C53T <-> ESP32-S3 mode sync, 5s heartbeat, legacy FW fallback,
 *                 battery % mapping, WiFi config validation)
 */
#include "esp_comm_host.h"
#include "bridge_sync.h"
#include "mdns_responder.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int checks_run = 0;
static int checks_failed = 0;

#define CHECK(cond, msg) do { \
    checks_run++; \
    if (!(cond)) { \
        fprintf(stderr, "FAIL: %s (line %d)\n", msg, __LINE__); \
        checks_failed++; \
    } \
} while (0)

static void test_frame_roundtrip_and_resync(void)
{
    uint8_t wire[64];
    const uint8_t pl[3] = { 0x60, 0x01, 0xAA };
    size_t n = ech_encode_frame(ECH_CMD_SET_PARAM, pl, 3, wire, sizeof(wire));
    CHECK(n == 8, "encoded frame length is 4 + 3 + 1");
    CHECK(wire[0] == 0xAA && wire[1] == ECH_CMD_SET_PARAM, "sync & cmd match");

    /* Feed noisy ASCII shell banner containing stray 0xAA and bad checksum before valid frame */
    ech_decoder_t dec;
    ech_decoder_init(&dec);
    ech_frame_t f;
    memset(&f, 0, sizeof(f));

    const uint8_t noise[] = { 'O', 'K', '\r', '\n', 0xAA, 0x92, 0x00, 0x02, 0x01, 0x02, 0xFF, /* bad chk */
                              0xAA, 0x01, 0xFF, 0xFF /* oversize length */ };
    bool got = false;
    for (size_t i = 0; i < sizeof(noise); i++) {
        if (ech_decoder_feed(&dec, noise[i], &f)) got = true;
    }
    CHECK(!got, "noise/corrupt frames must not emit a valid frame");
    CHECK(dec.bad_checksum >= 1, "bad checksum counted");

    for (size_t i = 0; i < n; i++) {
        if (ech_decoder_feed(&dec, wire[i], &f)) got = true;
    }
    CHECK(got && f.cmd == ECH_CMD_SET_PARAM && f.len == 3 &&
          memcmp(f.payload, pl, 3) == 0, "resynced and decoded valid frame after noise");
}

static void test_state_and_legacy_fallback(void)
{
    /* Full STATE including 0x60..0x64 WiFi+Batt keys */
    uint8_t pl[96];
    size_t p = 0;
    pl[p++] = 1; /* STATE_VERSION */
    pl[p++] = 0x01; pl[p++] = 1; pl[p++] = 0; /* mode = scope */
    pl[p++] = 0x14; pl[p++] = 1; pl[p++] = 1; /* running = 1 */
    pl[p++] = 0x53; pl[p++] = 1; pl[p++] = 1; /* dual_dmm = 1 */
    pl[p++] = 0x20; pl[p++] = 1; pl[p++] = 1; /* ch1_enabled = 1 */
    pl[p++] = 0x23; pl[p++] = 1; pl[p++] = 1; /* ch1_probe = x10 */
    pl[p++] = 0x27; pl[p++] = 4; float z = 128.5f; memcpy(pl + p, &z, 4); p += 4;
    pl[p++] = 0x60; pl[p++] = 1; pl[p++] = 2; /* wifi_mode = STA */
    pl[p++] = 0x61; pl[p++] = 1; pl[p++] = 3; /* wifi_state = STA connected */
    pl[p++] = 0x62; pl[p++] = 4; uint32_t ip = 0x2A01A8C0u; memcpy(pl + p, &ip, 4); p += 4;
    pl[p++] = 0x63; pl[p++] = 1; pl[p++] = 1; /* clients = 1 */
    pl[p++] = 0x64; pl[p++] = 1; pl[p++] = 74; /* esp_batt = 74% */

    ech_state_t st;
    CHECK(ech_parse_state(pl, (uint16_t)p, &st), "parse STATE with WiFi keys");
    CHECK(st.mode == 0 && st.running == 1 && st.dual_dmm == 1, "scope fields decoded");
    CHECK(st.ch[0].enabled == 1 && st.ch[0].probe == 1 && fabsf(st.ch[0].zero - 128.5f) < 0.01f, "CH1 fields decoded");
    CHECK(st.has_wifi_keys && st.wifi_mode == 2 && st.wifi_state == 3 &&
          st.wifi_ip == 0x2A01A8C0u && st.wifi_clients == 1 && st.wifi_batt == 74, "WiFi+Batt fields decoded");

    /* Legacy STATE without 0x60..0x64 */
    uint8_t legacy[10] = { 1, 0x01, 1, 1, 0x30, 1, 0 };
    CHECK(ech_parse_state(legacy, 7, &st), "parse legacy STATE");
    CHECK(!st.has_wifi_keys && st.mode == 1, "legacy firmware sets has_wifi_keys=false");
}

static void test_meter_and_waveform_parsers(void)
{
    /* METER_FRAME: <IfhBBBBBB + unit + disp */
    uint8_t m[40];
    size_t p = 0;
    uint32_t cnt = 12; float val = 12.64f; int16_t bcd = 1264;
    memcpy(m + p, &cnt, 4); p += 4;
    memcpy(m + p, &val, 4); p += 4;
    memcpy(m + p, &bcd, 2); p += 2;
    m[p++] = 2; /* dp */
    m[p++] = 1; /* class=normal */
    m[p++] = 0x04; /* autorange */
    m[p++] = 0; /* DC V */
    m[p++] = 0; /* variant */
    m[p++] = 1; /* unit_len */
    m[p++] = 'V';
    m[p++] = 5; /* disp_len */
    memcpy(m + p, "12.64", 5); p += 5;

    ech_meter_t mr;
    CHECK(ech_parse_meter(m, (uint16_t)p, &mr), "parse METER_FRAME");
    CHECK(mr.update_count == 12 && fabsf(mr.value - 12.64f) < 0.001f &&
          strcmp(mr.unit, "V") == 0 && strcmp(mr.display, "12.64") == 0, "meter values match");

    /* WAVEFORM_FRAME: 24 B header + 4 samples */
    uint8_t w[28];
    memset(w, 0, sizeof(w));
    uint32_t fid = 100; uint16_t sc = 4, hl = 24, cpd = 32, skip = 0;
    uint32_t rate = 25000, uv = 1000000;
    memcpy(w + 0, &fid, 4);
    w[4] = 0; /* CH1 */
    w[5] = 0x06; /* measured flags */
    w[6] = 15; /* tb */
    w[7] = 6; /* vdiv */
    memcpy(w + 8, &sc, 2);
    memcpy(w + 10, &hl, 2);
    memcpy(w + 12, &rate, 4);
    memcpy(w + 16, &uv, 4);
    memcpy(w + 20, &cpd, 2);
    memcpy(w + 22, &skip, 2);
    w[24] = 128; w[25] = 227; w[26] = 3; w[27] = 100;

    ech_waveform_t wf;
    CHECK(ech_parse_waveform(w, sizeof(w), &wf), "parse valid WAVEFORM_FRAME");
    CHECK(wf.frame_id == 100 && wf.sample_count == 4 && wf.samples[1] == 227, "waveform fields match");

    /* Reject SYNTHETIC flag (0x08) */
    w[5] |= 0x08;
    CHECK(!ech_parse_waveform(w, sizeof(w), &wf), "reject SYNTHETIC waveform");
}

static void test_bridge_sync_no_pingpong_and_heartbeat(void)
{
    bridge_sync_t s;
    bridge_sync_init(&s, 0 /* AUTO */);
    bridge_sync_on_wifi_status_change(&s, 1 /* AP */, 0x0104A8C0u, 0, 88);
    bridge_sync_on_usb_connect(&s, true);

    /* First poll after USB attach: ESP32 must push NVS mode + status, NOT adopt scope's default */
    bridge_sync_action_t a = bridge_sync_on_scope_state(&s, 1 /* scope had stale AP */, 1000);
    CHECK(!a.adopt_mode_from_scope && a.push_mode && a.push_status, "attach pushes ESP32 NVS mode without adopting scope");
    /* I3 test: if mode push FAILS on USB, mode_push_pending MUST stay true and NOT adopt stale scope mode */
    bridge_sync_mark_pushed(&s, 0, false, true, 1000);
    a = bridge_sync_on_scope_state(&s, 1, 1200);
    CHECK(!a.adopt_mode_from_scope && a.push_mode, "failed mode push retries instead of adopting stale scope mode");

    /* Now mode push succeeds */
    bridge_sync_mark_pushed(&s, 0, true, true, 1200);

    /* Steady state at +2s: nothing to do */
    a = bridge_sync_on_scope_state(&s, 0, 3200);
    CHECK(!a.adopt_mode_from_scope && !a.push_mode && !a.push_status, "steady state quiet at +2s");

    /* Heartbeat due at +5s (5000 ms) */
    a = bridge_sync_on_scope_state(&s, 0, 6300);
    CHECK(!a.adopt_mode_from_scope && !a.push_mode && a.push_status, "5s heartbeat triggers status push");
    bridge_sync_mark_pushed(&s, 0, false, true, 6300);

    /* User toggles mode on 2C53T LCD menu to STA (2) */
    a = bridge_sync_on_scope_state(&s, 2, 7000);
    CHECK(a.adopt_mode_from_scope && a.new_mode == 2 && !a.push_mode, "adopt mode changed on 2C53T LCD");

    /* I3 test: User changes mode in Phone WebUI to AP (1) WHILE an older heartbeat push finishes */
    bridge_sync_on_local_mode_change(&s, 1);
    bridge_sync_mark_pushed(&s, 2 /* stale mode from in-flight push */, true, true, 7200);
    a = bridge_sync_on_scope_state(&s, 2 /* scope still has 2 */, 7500);
    CHECK(!a.adopt_mode_from_scope && a.push_mode, "concurrent local mode change survives in-flight push completion");
    bridge_sync_mark_pushed(&s, 1, true, true, 7500);

    /* Battery % change triggers status push */
    bridge_sync_on_wifi_status_change(&s, 1, 0x0104A8C0u, 1, 80);
    a = bridge_sync_on_scope_state(&s, 1, 8000);
    CHECK(a.push_status && !a.push_mode, "battery/client change triggers status push");
    bridge_sync_mark_pushed(&s, 1, false, true, 8000);

    /* Legacy firmware (no WiFi keys): never pushes */
    bridge_sync_on_usb_connect(&s, false);
    a = bridge_sync_on_scope_state(&s, 0, 20000);
    CHECK(!a.adopt_mode_from_scope && !a.push_mode && !a.push_status, "legacy FW skips all WiFi pushes");
}

static void test_wifi_cfg_validation_and_battery_curve(void)
{
    wifi_cfg_t cur;
    wifi_cfg_defaults(&cur);
    CHECK(cur.mode == 0 && strcmp(cur.ap_pass, "openscope") == 0, "defaults are AUTO + openscope");

    wifi_cfg_update_t req;
    wifi_cfg_t out;
    char err[64];

    /* Review Focus #4: reject 1..7 char AP password */
    memset(&req, 0, sizeof(req));
    req.mode = 1;
    strcpy(req.ap_pass, "12345");
    CHECK(!wifi_cfg_validate_update(&cur, &req, &out, err, sizeof(err)), "reject 5-char WPA2 AP password");

    /* Empty password preserves existing AP & STA passwords */
    strcpy(cur.sta_ssid, "GarageWiFi");
    strcpy(cur.sta_pass, "secret123");
    memset(&req, 0, sizeof(req));
    req.mode = 2;
    req.has_sta_ssid = true;
    strcpy(req.sta_ssid, "GarageWiFi");
    req.sta_pass[0] = '\0';
    req.ap_pass[0] = '\0';
    CHECK(wifi_cfg_validate_update(&cur, &req, &out, err, sizeof(err)), "valid update with empty passwords");
    CHECK(out.mode == 2 && strcmp(out.sta_pass, "secret123") == 0 && strcmp(out.ap_pass, "openscope") == 0,
          "empty password fields preserve saved passwords");

    /* I4 test: partial update omitting sta_ssid preserves existing sta_ssid */
    memset(&req, 0, sizeof(req));
    req.mode = 1;
    req.has_sta_ssid = false;
    CHECK(wifi_cfg_validate_update(&cur, &req, &out, err, sizeof(err)), "partial update omitting sta_ssid succeeds");
    CHECK(out.mode == 1 && strcmp(out.sta_ssid, "GarageWiFi") == 0 && strcmp(out.sta_pass, "secret123") == 0,
          "partial update preserves saved sta_ssid");

    /* I4 test: out-of-range int mode (e.g. 256) rejected without u8 wraparound */
    req.mode = 256;
    CHECK(!wifi_cfg_validate_update(&cur, &req, &out, err, sizeof(err)), "reject mode=256 (no uint8 wrap)");

    /* Invalid mode rejected */
    req.mode = 9;
    CHECK(!wifi_cfg_validate_update(&cur, &req, &out, err, sizeof(err)), "reject mode=9");

    /* LiPo 1S mV -> % curve (0xFF when USB/no battery < 2500 mV) */
    CHECK(bridge_lipo_mv_to_pct(0) == 0xFF, "0 mV -> USB/unknown (0xFF)");
    CHECK(bridge_lipo_mv_to_pct(1800) == 0xFF, "1800 mV -> USB/unknown (0xFF)");
    CHECK(bridge_lipo_mv_to_pct(3100) == 0, "3100 mV -> 0%");
    CHECK(bridge_lipo_mv_to_pct(3800) >= 45 && bridge_lipo_mv_to_pct(3800) <= 65, "3800 mV -> ~55%");
    CHECK(bridge_lipo_mv_to_pct(4200) == 100, "4200 mV -> 100%");

    /* SET_WIFI_TEXT AP password encoder round-trip */
    {
        uint8_t wire[80];
        size_t n = ech_encode_set_wifi_text(ECH_WIFI_TEXT_AP_PASS, "openscope", wire, sizeof(wire));
        CHECK(n == 5u + 2u + 9u, "SET_WIFI_TEXT wire length is 16 B");
        ech_decoder_t dec;
        ech_frame_t f;
        ech_decoder_init(&dec);
        bool got = false;
        for (size_t i = 0; i < n; i++) {
            if (ech_decoder_feed(&dec, wire[i], &f)) got = true;
        }
        CHECK(got && f.cmd == ECH_CMD_SET_WIFI_TEXT && f.len == 11u &&
              f.payload[0] == ECH_WIFI_TEXT_AP_PASS && f.payload[1] == 9u &&
              memcmp(f.payload + 2, "openscope", 9) == 0,
              "SET_WIFI_TEXT round-trip decoded cleanly");
        char too_long[70];
        memset(too_long, 'x', 64);
        too_long[64] = '\0';
        CHECK(ech_encode_set_wifi_text(ECH_WIFI_TEXT_AP_PASS, too_long, wire, sizeof(wire)) == 0,
              "SET_WIFI_TEXT rejects >63 char password");
    }

    /* mDNS RFC 6762 query matching + A record builder */
    {
        const uint8_t q_hit[] = {
            0x00,0x00, 0x00,0x00, 0x00,0x01, 0x00,0x00, 0x00,0x00, 0x00,0x00,
            9,'O','p','e','n','S','c','o','p','e', 5,'L','O','C','A','L', 0,
            0x00,0x01, 0x80,0x01
        };
        bool want_u = false;
        CHECK(mdns_query_matches_host(q_hit, sizeof(q_hit), "openscope", &want_u) && want_u,
              "mDNS matches OpenScope.LOCAL (case-insensitive + QU bit)");

        const uint8_t q_other[] = {
            0x00,0x00, 0x00,0x00, 0x00,0x01, 0x00,0x00, 0x00,0x00, 0x00,0x00,
            5,'o','t','h','e','r', 5,'l','o','c','a','l', 0,
            0x00,0x01, 0x00,0x01
        };
        CHECK(!mdns_query_matches_host(q_other, sizeof(q_other), "openscope", &want_u),
              "mDNS ignores unrelated .local host");

        uint8_t resp[128];
        size_t rn = mdns_build_a_response("openscope", 0xC300A8C0u /* 192.168.0.195 */, resp, sizeof(resp));
        CHECK(rn == 12u + 17u + 14u && resp[2] == 0x84u && resp[7] == 1u &&
              resp[rn - 4] == 192 && resp[rn - 3] == 168 && resp[rn - 2] == 0 && resp[rn - 1] == 195,
              "mDNS builds valid RFC 6762 A response for 192.168.0.195");
    }
}

int main(void)
{
    test_frame_roundtrip_and_resync();
    test_state_and_legacy_fallback();
    test_meter_and_waveform_parsers();
    test_bridge_sync_no_pingpong_and_heartbeat();
    test_wifi_cfg_validation_and_battery_curve();
    printf("test_bridge_host: %d/%d checks passed\n", checks_run - checks_failed, checks_run);
    return checks_failed ? 1 : 0;
}

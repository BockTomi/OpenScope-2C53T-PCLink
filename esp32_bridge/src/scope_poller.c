#include "scope_poller.h"

#include "bridge_sync.h"
#include "esp_comm_host.h"
#include "usb_cdc_host.h"

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/stream_buffer.h"
#include "freertos/task.h"

#include <math.h>
#include <stdio.h>
#include <string.h>

static const char *TAG = "scope_poll";

#define RX_STREAM_SIZE      4096u
#define CMD_QUEUE_LEN       16u
#define WAVE_WS_HDR_LEN     24u
#define WAVE_WS_MAX_LEN     (WAVE_WS_HDR_LEN + 1024u)

typedef struct {
    scope_poller_cfg_t  cfg;
    StreamBufferHandle_t rx_stream;
    QueueHandle_t       cmd_queue;
    SemaphoreHandle_t   snap_mutex;

    ech_decoder_t       dec;
    ech_frame_t         rx_frame;
    bridge_sync_t       sync;

    volatile bool       usb_connected;
    volatile bool       usb_just_connected;
    volatile uint8_t    ws_clients;

    /* Snapshot protected by snap_mutex */
    bool                has_status;
    bool                has_state;
    bool                has_meter;
    ech_status_t        status;
    ech_state_t         state;
    ech_meter_t         meter;
    uint8_t             wifi_mode;
    uint8_t             wifi_state;
    uint32_t            wifi_ip;
    uint8_t             esp_batt_pct;
    uint16_t            esp_batt_mv;
    char                wifi_ap_pass[64];
    bool                ap_pass_dirty;

    uint32_t            last_frame_gen;
    uint8_t             wave_ws_buf[WAVE_WS_MAX_LEN];
    char                json_buf[1600];
} poller_t;

static poller_t s_p;

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000LL);
}

static void on_usb_rx(const uint8_t *data, size_t len, void *ctx)
{
    (void)ctx;
    if (s_p.rx_stream && data && len > 0) {
        xStreamBufferSend(s_p.rx_stream, data, len, 0);
    }
}

static void on_usb_conn(bool connected, void *ctx)
{
    (void)ctx;
    s_p.usb_connected = connected;
    if (connected) {
        s_p.usb_just_connected = true;
        xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
        s_p.ap_pass_dirty = true;
        xSemaphoreGive(s_p.snap_mutex);
    } else {
        xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
        bridge_sync_on_usb_disconnect(&s_p.sync);
        s_p.has_status = false;
        s_p.has_state = false;
        s_p.has_meter = false;
        xSemaphoreGive(s_p.snap_mutex);

        if (s_p.cfg.on_json) {
            /* Dedicated stack buffer avoids data race with poller_task's s_p.json_buf */
            char disc_json[512];
            size_t n = scope_poller_get_snapshot_json(disc_json, sizeof(disc_json));
            if (n > 0) s_p.cfg.on_json(disc_json, n);
        }
    }
}

static bool send_and_wait(const uint8_t *wire, size_t wlen, uint8_t expect_cmd,
                          uint32_t timeout_ms, ech_frame_t *out)
{
    if (!s_p.usb_connected || wlen == 0) return false;
    if (usb_cdc_host_write(wire, wlen, 250u) != ESP_OK) return false;

    uint32_t deadline = now_ms() + timeout_ms;
    uint8_t chunk[128];
    while (s_p.usb_connected) {
        uint32_t cur = now_ms();
        if ((int32_t)(deadline - cur) <= 0) return false;
        uint32_t wait_ms = deadline - cur;
        if (wait_ms > 50u) wait_ms = 50u;
        size_t got = xStreamBufferReceive(s_p.rx_stream, chunk, sizeof(chunk),
                                          pdMS_TO_TICKS(wait_ms));
        for (size_t i = 0; i < got; i++) {
            if (ech_decoder_feed(&s_p.dec, chunk[i], out)) {
                if (out->cmd == expect_cmd) {
                    return true;
                }
                if (out->cmd == ECH_RSP_NAK) {
                    return false;
                }
            }
        }
    }
    return false;
}

static void drain_rx_stream(void)
{
    uint8_t tmp[128];
    while (xStreamBufferReceive(s_p.rx_stream, tmp, sizeof(tmp), 0) > 0) {
    }
    ech_decoder_init(&s_p.dec);
}

static void json_escape(const char *src, char *dst, size_t cap)
{
    size_t j = 0;
    for (size_t i = 0; src && src[i] && j + 2u < cap; i++) {
        char c = src[i];
        if (c == '"' || c == '\\') {
            dst[j++] = '\\';
            dst[j++] = c;
        } else if ((unsigned char)c >= 0x20u) {
            dst[j++] = c;
        }
    }
    if (cap > 0) dst[j] = '\0';
}

size_t scope_poller_get_snapshot_json(char *buf, size_t cap)
{
    if (!buf || cap < 64u || !s_p.snap_mutex) return 0;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    bool usb = s_p.usb_connected;
    bool has_st = s_p.has_state;
    bool has_stat = s_p.has_status;
    bool has_m = s_p.has_meter;
    ech_status_t status = s_p.status;
    ech_state_t st = s_p.state;
    ech_meter_t mr = s_p.meter;
    uint8_t wmode = s_p.wifi_mode;
    uint8_t wstate = s_p.wifi_state;
    uint32_t wip = s_p.wifi_ip;
    uint8_t eb_pct = s_p.esp_batt_pct;
    uint16_t eb_mv = s_p.esp_batt_mv;
    xSemaphoreGive(s_p.snap_mutex);

    char fw_esc[64], m_unit[24], m_disp[32];
    json_escape(has_stat ? status.fw_version : "", fw_esc, sizeof(fw_esc));
    json_escape(has_m ? mr.unit : "", m_unit, sizeof(m_unit));
    json_escape(has_m ? mr.display : "", m_disp, sizeof(m_disp));

    char ip_str[20];
    if (wip != 0u) {
        snprintf(ip_str, sizeof(ip_str), "%u.%u.%u.%u",
                 (unsigned)(wip & 0xFFu), (unsigned)((wip >> 8) & 0xFFu),
                 (unsigned)((wip >> 16) & 0xFFu), (unsigned)((wip >> 24) & 0xFFu));
    } else {
        strcpy(ip_str, "");
    }

    int n = snprintf(
        buf, cap,
        "{\"type\":\"snap\",\"usb\":%s,\"fw\":\"%s\",\"batt\":%u,\"batt_mv\":%u,\"chg\":%s,"
        "\"esp_batt\":%u,\"esp_batt_mv\":%u,"
        "\"wifi\":{\"mode\":%u,\"state\":%u,\"ip\":\"%s\",\"has_menu\":%s},",
        usb ? "true" : "false", fw_esc,
        has_stat ? (unsigned)status.battery_pct : 0u,
        has_stat ? (unsigned)status.battery_mv : 0u,
        (has_stat && (status.flags & 0x01u)) ? "true" : "false",
        (unsigned)eb_pct, (unsigned)eb_mv,
        (unsigned)wmode, (unsigned)wstate, ip_str,
        (has_st && st.has_wifi_keys) ? "true" : "false");

    if (n < 0 || (size_t)n >= cap) return 0;
    size_t pos = (size_t)n;

    if (has_st) {
        n = snprintf(
            buf + pos, cap - pos,
            "\"state\":{\"mode\":%u,\"running\":%u,\"tb\":%u,\"rate\":%lu,\"cpd\":%u,"
            "\"trig_mode\":%u,\"trig_edge\":%u,\"trig_src\":%u,\"trig_lvl\":%d,\"trig_x\":%ld,\"trig_st\":%u,"
            "\"grat\":%u,\"softtrig\":%u,\"persist\":%u,\"math\":%u,\"math_op\":%u,"
            "\"view\":%u,\"readout\":%u,\"act_ch\":%u,\"dual_dmm\":%u,\"acq\":%u,\"acq_act\":%u,\"own_fpga\":%u,"
            "\"m_fn\":%u,\"m_lay\":%u,\"m_rel\":%u,\"m_hold\":%u,"
            "\"sg\":{\"on\":%u,\"w\":%u,\"f\":%.2f,\"fa\":%.2f,\"a\":%.2f,\"o\":%.2f,\"d\":%u},"
            "\"ch1\":{\"en\":%u,\"vd\":%u,\"cpl\":%u,\"prb\":%u,\"uv\":%lu,\"pos\":%d,\"z\":%.2f},"
            "\"ch2\":{\"en\":%u,\"vd\":%u,\"cpl\":%u,\"prb\":%u,\"uv\":%lu,\"pos\":%d,\"z\":%.2f}},",
            (unsigned)st.mode, (unsigned)st.running, (unsigned)st.timebase,
            (unsigned long)st.sample_rate, (unsigned)st.counts_per_div,
            (unsigned)st.trig_mode, (unsigned)st.trig_edge, (unsigned)st.trig_source,
            (int)st.trig_level, (long)st.trig_x, (unsigned)st.trig_state,
            (unsigned)st.graticule, (unsigned)st.softtrig, (unsigned)st.persist,
            (unsigned)st.math, (unsigned)st.math_op,
            (unsigned)st.view, (unsigned)st.readout, (unsigned)st.active_ch,
            (unsigned)st.dual_dmm, (unsigned)st.acq_mode, (unsigned)st.acq_active, (unsigned)st.own_fpga,
            (unsigned)st.meter_function, (unsigned)st.meter_layout, (unsigned)st.meter_rel, (unsigned)st.meter_hold,
            (unsigned)st.sg_output, (unsigned)st.sg_wave, (double)st.sg_freq, (double)st.sg_freq_actual,
            (double)st.sg_amp, (double)st.sg_offset, (unsigned)st.sg_duty,
            (unsigned)st.ch[0].enabled, (unsigned)st.ch[0].vdiv, (unsigned)st.ch[0].coupling,
            (unsigned)st.ch[0].probe, (unsigned long)st.ch[0].uv_per_div, (int)st.ch[0].pos, (double)st.ch[0].zero,
            (unsigned)st.ch[1].enabled, (unsigned)st.ch[1].vdiv, (unsigned)st.ch[1].coupling,
            (unsigned)st.ch[1].probe, (unsigned long)st.ch[1].uv_per_div, (int)st.ch[1].pos, (double)st.ch[1].zero);
    } else {
        n = snprintf(buf + pos, cap - pos, "\"state\":null,");
    }
    if (n < 0 || pos + (size_t)n >= cap) return 0;
    pos += (size_t)n;

    if (has_m) {
        char val_str[32];
        if (isfinite(mr.value)) {
            snprintf(val_str, sizeof(val_str), "%.6g", (double)mr.value);
        } else {
            strcpy(val_str, "null");
        }
        n = snprintf(
            buf + pos, cap - pos,
            "\"meter\":{\"cnt\":%lu,\"val\":%s,\"cls\":%u,\"flags\":%u,"
            "\"sub\":%u,\"unit\":\"%s\",\"disp\":\"%s\"}}",
            (unsigned long)mr.update_count, val_str,
            (unsigned)mr.result_class, (unsigned)mr.flags,
            (unsigned)mr.submode, m_unit, m_disp);
    } else {
        n = snprintf(buf + pos, cap - pos, "\"meter\":null}");
    }
    if (n < 0 || pos + (size_t)n >= cap) return 0;
    return pos + (size_t)n;
}

static void broadcast_snapshot(void)
{
    if (!s_p.cfg.on_json || s_p.ws_clients == 0u) return;
    size_t n = scope_poller_get_snapshot_json(s_p.json_buf, sizeof(s_p.json_buf));
    if (n > 0) {
        s_p.cfg.on_json(s_p.json_buf, n);
    }
}

static void emit_waveform_bin(const ech_waveform_t *wf, float zero_cnt, uint8_t probe_idx)
{
    if (!s_p.cfg.on_wave || s_p.ws_clients == 0u) return;
    if (wf->sample_count == 0 || wf->sample_count > 1024u) return;

    uint8_t *b = s_p.wave_ws_buf;
    b[0] = 'W';
    b[1] = wf->channel;
    b[2] = wf->flags;
    b[3] = wf->timebase_idx;
    b[4] = wf->vdiv_idx;
    b[5] = probe_idx;
    memcpy(b + 6,  &wf->sample_count, 2);
    memcpy(b + 8,  &wf->head_skip, 2);
    memcpy(b + 10, &wf->counts_per_div, 2);
    memcpy(b + 12, &wf->sample_rate_hz, 4);
    memcpy(b + 16, &wf->uv_per_div, 4);
    memcpy(b + 20, &zero_cnt, 4);
    memcpy(b + WAVE_WS_HDR_LEN, wf->samples, wf->sample_count);

    s_p.cfg.on_wave(b, (size_t)WAVE_WS_HDR_LEN + wf->sample_count);
}

static void push_wifi_to_scope(bool push_mode, bool push_status)
{
    char ap_pw[64];
    bool send_pw = false;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    uint8_t mode = s_p.sync.local_mode;
    uint8_t st = s_p.sync.wifi_state;
    uint32_t ip = s_p.sync.wifi_ip;
    uint8_t cli = s_p.sync.wifi_clients;
    uint8_t batt = s_p.sync.wifi_batt;
    strncpy(ap_pw, s_p.wifi_ap_pass, sizeof(ap_pw) - 1u);
    ap_pw[sizeof(ap_pw) - 1u] = '\0';
    send_pw = s_p.ap_pass_dirty && (ap_pw[0] != '\0');
    xSemaphoreGive(s_p.snap_mutex);

    uint8_t wire[80];
    size_t n;
    bool mode_ok = false;
    bool status_ok = false;
    bool pw_handled = false;
    if (push_mode) {
        n = ech_encode_set_param_u8(ECH_KEY_WIFI_MODE, mode, wire, sizeof(wire));
        mode_ok = send_and_wait(wire, n, ECH_RSP_STATE, 300u, &s_p.rx_frame);
    }
    if (push_status) {
        bool ok1 = send_and_wait(wire, ech_encode_set_param_u8(ECH_KEY_WIFI_STATE, st, wire, sizeof(wire)),
                                 ECH_RSP_STATE, 300u, &s_p.rx_frame);
        bool ok2 = send_and_wait(wire, ech_encode_set_param_u32(ECH_KEY_WIFI_IP, ip, wire, sizeof(wire)),
                                 ECH_RSP_STATE, 300u, &s_p.rx_frame);
        bool ok3 = send_and_wait(wire, ech_encode_set_param_u8(ECH_KEY_WIFI_CLIENTS, cli, wire, sizeof(wire)),
                                 ECH_RSP_STATE, 300u, &s_p.rx_frame);
        bool ok4 = send_and_wait(wire, ech_encode_set_param_u8(ECH_KEY_WIFI_BATT, batt, wire, sizeof(wire)),
                                 ECH_RSP_STATE, 300u, &s_p.rx_frame);
        status_ok = ok1 && ok2 && ok3 && ok4;
    }
    if (send_pw) {
        n = ech_encode_set_wifi_text(ECH_WIFI_TEXT_AP_PASS, ap_pw, wire, sizeof(wire));
        s_p.rx_frame.cmd = 0;
        bool ok_pw = send_and_wait(wire, n, ECH_RSP_ACK, 300u, &s_p.rx_frame);
        /* Clear dirty on ACK or explicit NAK (older 2C53T FW without 0x2C); retry on USB timeout */
        pw_handled = ok_pw || (s_p.rx_frame.cmd == ECH_RSP_NAK);
    }
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    bridge_sync_mark_pushed(&s_p.sync, mode, mode_ok, status_ok, now_ms());
    if (pw_handled && strcmp(s_p.wifi_ap_pass, ap_pw) == 0) {
        s_p.ap_pass_dirty = false;
    }
    xSemaphoreGive(s_p.snap_mutex);
}

static bool poll_state_and_sync(void)
{
    uint8_t wire[8];
    size_t n = ech_encode_frame(ECH_CMD_GET_STATE, NULL, 0, wire, sizeof(wire));
    if (!send_and_wait(wire, n, ECH_RSP_STATE, 350u, &s_p.rx_frame)) {
        return false;
    }
    ech_state_t st;
    if (!ech_parse_state(s_p.rx_frame.payload, s_p.rx_frame.len, &st)) {
        return false;
    }

    bridge_sync_action_t act;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    bool first_attach = !s_p.has_state;
    s_p.state = st;
    s_p.has_state = true;
    if (first_attach) {
        bridge_sync_on_usb_connect(&s_p.sync, st.has_wifi_keys);
    }
    act = bridge_sync_on_scope_state(&s_p.sync, st.wifi_mode, now_ms());
    xSemaphoreGive(s_p.snap_mutex);

    if (act.adopt_mode_from_scope && s_p.cfg.on_mode_req) {
        ESP_LOGI(TAG, "2C53T LCD menu changed WiFi mode -> %u", act.new_mode);
        s_p.cfg.on_mode_req(act.new_mode);
    }
    bool pw_dirty = false;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    pw_dirty = s_p.ap_pass_dirty && st.has_wifi_keys;
    xSemaphoreGive(s_p.snap_mutex);
    if (act.push_mode || act.push_status || pw_dirty) {
        push_wifi_to_scope(act.push_mode, act.push_status);
    }
    return true;
}

static void process_one_cmd(const scope_cmd_t *c)
{
    uint8_t wire[16];
    size_t n = 0;
    uint8_t expect = ECH_RSP_STATE;

    switch (c->kind) {
    case SCOPE_CMD_SET_PARAM_U8:
        n = ech_encode_set_param_u8(c->key_or_id, (uint8_t)c->ival, wire, sizeof(wire));
        break;
    case SCOPE_CMD_SET_PARAM_I16:
        n = ech_encode_set_param_i16(c->key_or_id, (int16_t)c->ival, wire, sizeof(wire));
        break;
    case SCOPE_CMD_SET_PARAM_U32:
        n = ech_encode_set_param_u32(c->key_or_id, (uint32_t)c->ival, wire, sizeof(wire));
        break;
    case SCOPE_CMD_SET_PARAM_I32:
        n = ech_encode_set_param_i32(c->key_or_id, c->ival, wire, sizeof(wire));
        break;
    case SCOPE_CMD_SET_PARAM_F32:
        n = ech_encode_set_param_f32(c->key_or_id, c->fval, wire, sizeof(wire));
        break;
    case SCOPE_CMD_SET_MODE: {
        uint8_t m = (uint8_t)c->ival;
        n = ech_encode_frame(ECH_CMD_SET_MODE, &m, 1u, wire, sizeof(wire));
        break;
    }
    case SCOPE_CMD_BUTTON: {
        uint8_t bid = c->key_or_id;
        n = ech_encode_frame(ECH_CMD_BUTTON, &bid, 1u, wire, sizeof(wire));
        expect = ECH_RSP_ACK;
        break;
    }
    case SCOPE_CMD_ACTION: {
        uint8_t pl[2] = { c->key_or_id, (uint8_t)c->ival };
        n = ech_encode_frame(ECH_CMD_ACTION, pl, 2u, wire, sizeof(wire));
        expect = ECH_RSP_ACK;
        break;
    }
    }

    if (n > 0 && send_and_wait(wire, n, expect, 500u, &s_p.rx_frame)) {
        if (expect == ECH_RSP_STATE) {
            ech_state_t st;
            if (ech_parse_state(s_p.rx_frame.payload, s_p.rx_frame.len, &st)) {
                xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
                s_p.state = st;
                s_p.has_state = true;
                xSemaphoreGive(s_p.snap_mutex);
                broadcast_snapshot();
            }
        } else {
            if (poll_state_and_sync()) broadcast_snapshot();
        }
    }
}

static void poll_waveforms(void)
{
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    ech_state_t st = s_p.state;
    xSemaphoreGive(s_p.snap_mutex);

    uint8_t mask = (st.ch[0].enabled ? 0x01u : 0u) | (st.ch[1].enabled ? 0x02u : 0u);
    if (mask == 0u) return;

    uint8_t wire[8];
    size_t n = ech_encode_frame(ECH_CMD_GET_WAVEFORM, &mask, 1u, wire, sizeof(wire));
    if (usb_cdc_host_write(wire, n, 200u) != ESP_OK) return;

    int expected = ((mask & 0x01u) ? 1 : 0) + ((mask & 0x02u) ? 1 : 0);
    int received = 0;
    uint32_t deadline = now_ms() + 300u;
    uint8_t chunk[256];

    while (received < expected && s_p.usb_connected) {
        uint32_t cur = now_ms();
        if ((int32_t)(deadline - cur) <= 0) break;
        size_t got = xStreamBufferReceive(s_p.rx_stream, chunk, sizeof(chunk), pdMS_TO_TICKS(40));
        for (size_t i = 0; i < got; i++) {
            if (ech_decoder_feed(&s_p.dec, chunk[i], &s_p.rx_frame)) {
                if (s_p.rx_frame.cmd == ECH_RSP_WAVEFORM_FRAME) {
                    ech_waveform_t wf;
                    if (ech_parse_waveform(s_p.rx_frame.payload, s_p.rx_frame.len, &wf)) {
                        uint8_t ch = wf.channel;
                        emit_waveform_bin(&wf, st.ch[ch].zero, st.ch[ch].probe);
                        s_p.last_frame_gen = wf.frame_id;
                    }
                    received++;
                    if (received >= expected) break;
                } else if (s_p.rx_frame.cmd == ECH_RSP_NAK) {
                    return;
                }
            }
        }
    }
}

static void poller_task(void *arg)
{
    (void)arg;
    uint32_t last_status_ms = 0;
    uint32_t last_state_ms  = 0;
    uint32_t last_meter_ms  = 0;
    uint32_t last_wave_ms   = 0;

    while (true) {
        if (!s_p.usb_connected) {
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        if (s_p.usb_just_connected) {
            s_p.usb_just_connected = false;
            vTaskDelay(pdMS_TO_TICKS(150)); /* let 2C53T finish CDC settle */
            drain_rx_stream();
            last_status_ms = 0;
            last_state_ms = 0;
        }

        /* 1. High-priority queued commands from phone WebUI */
        scope_cmd_t cmd;
        while (xQueueReceive(s_p.cmd_queue, &cmd, 0) == pdTRUE) {
            process_one_cmd(&cmd);
        }

        uint32_t t = now_ms();

        /* 2. STATUS every 5s (battery %, FW version) */
        if (last_status_ms == 0 || (uint32_t)(t - last_status_ms) >= 5000u) {
            uint8_t wire[8];
            size_t n = ech_encode_frame(ECH_CMD_STATUS, NULL, 0, wire, sizeof(wire));
            if (send_and_wait(wire, n, ECH_RSP_STATUS, 350u, &s_p.rx_frame)) {
                ech_status_t st;
                if (ech_parse_status(s_p.rx_frame.payload, s_p.rx_frame.len, &st)) {
                    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
                    s_p.status = st;
                    s_p.has_status = true;
                    xSemaphoreGive(s_p.snap_mutex);
                }
            }
            last_status_ms = t;
        }

        /* 3. STATE + two-way WiFi sync every 1s (or immediately when push pending) */
        bool push_soon = false;
        xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
        push_soon = s_p.sync.mode_push_pending || s_p.sync.status_push_pending || s_p.ap_pass_dirty;
        xSemaphoreGive(s_p.snap_mutex);

        if (last_state_ms == 0 || push_soon || (uint32_t)(t - last_state_ms) >= 1000u) {
            if (poll_state_and_sync()) {
                broadcast_snapshot();
            }
            last_state_ms = t;
        }

        /* 4. Live Meter & Waveform streaming ONLY when phone client is connected */
        if (s_p.ws_clients > 0u && s_p.has_state) {
            xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
            uint8_t mode = s_p.state.mode;
            uint8_t dual = s_p.state.dual_dmm;
            xSemaphoreGive(s_p.snap_mutex);

            bool want_meter = (mode == 1u) || (mode == 0u && dual != 0u);
            if (want_meter && (uint32_t)(t - last_meter_ms) >= 125u) {
                uint8_t wire[8];
                size_t n = ech_encode_frame(ECH_CMD_GET_METER, NULL, 0, wire, sizeof(wire));
                if (send_and_wait(wire, n, ECH_RSP_METER_FRAME, 250u, &s_p.rx_frame)) {
                    ech_meter_t mr;
                    if (ech_parse_meter(s_p.rx_frame.payload, s_p.rx_frame.len, &mr)) {
                        xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
                        s_p.meter = mr;
                        s_p.has_meter = true;
                        xSemaphoreGive(s_p.snap_mutex);
                        broadcast_snapshot();
                    }
                }
                last_meter_ms = t;
            }

            if (mode == 0u && (uint32_t)(t - last_wave_ms) >= 55u) {
                poll_waveforms();
                last_wave_ms = now_ms();
            }
            vTaskDelay(pdMS_TO_TICKS(15));
        } else {
            vTaskDelay(pdMS_TO_TICKS(100));
        }
    }
}

esp_err_t scope_poller_start(const scope_poller_cfg_t *cfg)
{
    memset(&s_p, 0, sizeof(s_p));
    s_p.cfg = *cfg;
    s_p.esp_batt_pct = BRIDGE_BATT_UNKNOWN;
    bridge_sync_init(&s_p.sync, cfg->initial_wifi_mode);
    ech_decoder_init(&s_p.dec);

    s_p.rx_stream = xStreamBufferCreate(RX_STREAM_SIZE, 1);
    s_p.cmd_queue = xQueueCreate(CMD_QUEUE_LEN, sizeof(scope_cmd_t));
    s_p.snap_mutex = xSemaphoreCreateMutex();
    if (!s_p.rx_stream || !s_p.cmd_queue || !s_p.snap_mutex) {
        return ESP_ERR_NO_MEM;
    }

    esp_err_t err = usb_cdc_host_start(on_usb_rx, on_usb_conn, NULL);
    if (err != ESP_OK) return err;

    xTaskCreatePinnedToCore(poller_task, "scope_poll", 6144, NULL, 7, NULL, 1);
    ESP_LOGI(TAG, "Scope poller started on Core 1");
    return ESP_OK;
}

void scope_poller_set_ws_clients(uint8_t count)
{
    s_p.ws_clients = count;
    if (!s_p.snap_mutex) return;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    bridge_sync_on_wifi_status_change(&s_p.sync, s_p.wifi_state, s_p.wifi_ip,
                                      count, s_p.esp_batt_pct);
    xSemaphoreGive(s_p.snap_mutex);
}

void scope_poller_notify_wifi(uint8_t mode, uint8_t state, uint32_t ip_le,
                              uint8_t clients, uint8_t esp_batt_pct,
                              uint16_t esp_batt_mv, const char *ap_pass,
                              bool mode_changed_locally)
{
    if (!s_p.snap_mutex) return;
    xSemaphoreTake(s_p.snap_mutex, portMAX_DELAY);
    s_p.wifi_mode = mode;
    s_p.wifi_state = state;
    s_p.wifi_ip = ip_le;
    s_p.esp_batt_pct = esp_batt_pct;
    s_p.esp_batt_mv = esp_batt_mv;
    if (ap_pass && strncmp(s_p.wifi_ap_pass, ap_pass, sizeof(s_p.wifi_ap_pass) - 1u) != 0) {
        strncpy(s_p.wifi_ap_pass, ap_pass, sizeof(s_p.wifi_ap_pass) - 1u);
        s_p.wifi_ap_pass[sizeof(s_p.wifi_ap_pass) - 1u] = '\0';
        s_p.ap_pass_dirty = true;
    }
    if (mode_changed_locally) {
        bridge_sync_on_local_mode_change(&s_p.sync, mode);
    }
    bridge_sync_on_wifi_status_change(&s_p.sync, state, ip_le, clients, esp_batt_pct);
    xSemaphoreGive(s_p.snap_mutex);
}

bool scope_poller_enqueue_cmd(const scope_cmd_t *cmd)
{
    if (!cmd || !s_p.cmd_queue) return false;
    return xQueueSend(s_p.cmd_queue, cmd, pdMS_TO_TICKS(50)) == pdTRUE;
}

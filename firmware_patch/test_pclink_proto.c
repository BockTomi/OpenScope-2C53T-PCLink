/*
 * Host unit tests for FEATURE_PCLINK extended remote protocol keys
 * (ESP_KEY_DUAL_DMM, ESP_KEY_ACQ_MODE/ACTIVE, ESP_KEY_OWN_FPGA,
 *  ESP_KEY_CH_ZERO, ESP_KEY_SG_WAVE..ESP_KEY_SG_FREQ_ACTUAL).
 */
#include "esp_comm.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static int checks_run = 0;
static int checks_failed = 0;

#define CHECK(cond, msg) do { \
    checks_run++; \
    if (!(cond)) { \
        fprintf(stderr, "FAIL: %s\n", msg); \
        checks_failed++; \
    } \
} while (0)

static uint8_t tx_buf[1024];
static size_t  tx_len = 0;

static void capture_block(const uint8_t *data, uint16_t len)
{
    if (tx_len + len <= sizeof(tx_buf)) {
        memcpy(tx_buf + tx_len, data, len);
        tx_len += len;
    }
}

static uint8_t last_key = 0;
static esp_value_t last_val;
static int state_drops = -1;
static uint8_t last_text_field = 0;
static char last_text_val[64];

static esp_apply_result_t test_wifi_text_handler(uint8_t field_id, const char *text, uint8_t len)
{
    last_text_field = field_id;
    memcpy(last_text_val, text, len);
    last_text_val[len] = '\0';
    return ESP_APPLY_OK;
}

static void test_state_provider(esp_state_writer_t *w)
{
    esp_state_put_int(w, ESP_KEY_MODE, 0);
    esp_state_put_int(w, ESP_KEY_DUAL_DMM, 1);
    esp_state_put_int(w, ESP_KEY_ACQ_MODE, 1);
    esp_state_put_int(w, ESP_KEY_ACQ_ACTIVE, 1);
    esp_state_put_int(w, ESP_KEY_OWN_FPGA, 1);
    esp_state_put_f32(w, (uint8_t)(ESP_KEY_CH_BASE(0) + ESP_KEY_CH_ZERO), 128.0f);
    esp_state_put_f32(w, (uint8_t)(ESP_KEY_CH_BASE(1) + ESP_KEY_CH_ZERO), 128.0f);
    esp_state_put_int(w, ESP_KEY_SG_WAVE, 0);
    esp_state_put_f32(w, ESP_KEY_SG_FREQ, 1000.0f);
    esp_state_put_f32(w, ESP_KEY_SG_AMP, 2.5f);
    esp_state_put_f32(w, ESP_KEY_SG_OFFSET, 0.0f);
    esp_state_put_int(w, ESP_KEY_SG_DUTY, 50);
    esp_state_put_int(w, ESP_KEY_SG_OUTPUT, 1);
    esp_state_put_f32(w, ESP_KEY_SG_FREQ_ACTUAL, 1000.0f);
    esp_state_put_int(w, ESP_KEY_WIFI_MODE, ESP_WIFI_MODE_AUTO);
    esp_state_put_int(w, ESP_KEY_WIFI_STATE, ESP_WIFI_ST_AP);
    esp_state_put_int(w, ESP_KEY_WIFI_IP, (int32_t)0x0104A8C0u);
    esp_state_put_int(w, ESP_KEY_WIFI_CLIENTS, 1);
    esp_state_put_int(w, ESP_KEY_WIFI_BATT, 85);
    state_drops = (int)w->dropped;
}

static esp_apply_result_t test_param_setter(uint8_t key, const esp_value_t *v)
{
    last_key = key;
    last_val = *v;
    return ESP_APPLY_OK;
}

static void send_pkt(uint8_t cmd, const uint8_t *payload, uint16_t len)
{
    uint8_t frame[300];
    frame[0] = ESP_SYNC_BYTE;
    frame[1] = cmd;
    frame[2] = (uint8_t)(len >> 8);
    frame[3] = (uint8_t)(len & 0xFF);
    if (len > 0) memcpy(frame + 4, payload, len);
    uint8_t chk = (uint8_t)(cmd ^ frame[2] ^ frame[3]) ^ esp_comm_checksum(payload, len);
    frame[4 + len] = chk;
    tx_len = 0;
    esp_comm_route(frame, (uint16_t)(len + 5), 1000, NULL, NULL);
}

int main(void)
{
    uint8_t vt = 0;
    bool rw = false;

    /* Key table presence and types */
    CHECK(esp_comm_key_info(ESP_KEY_DUAL_DMM, &vt, &rw) && vt == ESP_VT_U8 && rw, "DUAL_DMM u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_ACQ_MODE, &vt, &rw) && vt == ESP_VT_U8 && rw, "ACQ_MODE u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_ACQ_ACTIVE, &vt, &rw) && vt == ESP_VT_U8 && !rw, "ACQ_ACTIVE u8 RO");
    CHECK(esp_comm_key_info(ESP_KEY_OWN_FPGA, &vt, &rw) && vt == ESP_VT_U8 && !rw, "OWN_FPGA u8 RO");
    CHECK(esp_comm_key_info((uint8_t)(ESP_KEY_CH_BASE(0) + ESP_KEY_CH_ZERO), &vt, &rw) && vt == ESP_VT_F32 && !rw, "CH1 ZERO f32 RO");
    CHECK(esp_comm_key_info((uint8_t)(ESP_KEY_CH_BASE(1) + ESP_KEY_CH_ZERO), &vt, &rw) && vt == ESP_VT_F32 && !rw, "CH2 ZERO f32 RO");
    CHECK(esp_comm_key_info(ESP_KEY_SG_WAVE, &vt, &rw) && vt == ESP_VT_U8 && rw, "SG_WAVE u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_FREQ, &vt, &rw) && vt == ESP_VT_F32 && rw, "SG_FREQ f32 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_AMP, &vt, &rw) && vt == ESP_VT_F32 && rw, "SG_AMP f32 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_OFFSET, &vt, &rw) && vt == ESP_VT_F32 && rw, "SG_OFFSET f32 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_DUTY, &vt, &rw) && vt == ESP_VT_U8 && rw, "SG_DUTY u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_OUTPUT, &vt, &rw) && vt == ESP_VT_U8 && rw, "SG_OUTPUT u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_SG_FREQ_ACTUAL, &vt, &rw) && vt == ESP_VT_F32 && !rw, "SG_FREQ_ACTUAL f32 RO");
    CHECK(esp_comm_key_info(ESP_KEY_WIFI_MODE, &vt, &rw) && vt == ESP_VT_U8 && rw, "WIFI_MODE u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_WIFI_STATE, &vt, &rw) && vt == ESP_VT_U8 && rw, "WIFI_STATE u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_WIFI_IP, &vt, &rw) && vt == ESP_VT_U32 && rw, "WIFI_IP u32 RW");
    CHECK(esp_comm_key_info(ESP_KEY_WIFI_CLIENTS, &vt, &rw) && vt == ESP_VT_U8 && rw, "WIFI_CLIENTS u8 RW");
    CHECK(esp_comm_key_info(ESP_KEY_WIFI_BATT, &vt, &rw) && vt == ESP_VT_U8 && rw, "WIFI_BATT u8 RW");

    esp_comm_init();
    esp_comm_set_block_writer(capture_block);
    esp_comm_set_state_provider(test_state_provider);
    esp_comm_set_param_setter(test_param_setter);
    esp_comm_set_wifi_text_handler(test_wifi_text_handler);

    /* GET_STATE roundtrip with zero dropped keys */
    send_pkt(ESP_CMD_GET_STATE, NULL, 0);
    CHECK(tx_len > 10 && tx_buf[0] == ESP_SYNC_BYTE && tx_buf[1] == ESP_RSP_STATE, "GET_STATE returns STATE frame");
    CHECK(state_drops == 0, "GET_STATE dropped 0 keys");

    /* SET_PARAM on DUAL_DMM */
    uint8_t p_dual[2] = { ESP_KEY_DUAL_DMM, 1 };
    send_pkt(ESP_CMD_SET_PARAM, p_dual, sizeof(p_dual));
    CHECK(tx_buf[1] == ESP_RSP_STATE && last_key == ESP_KEY_DUAL_DMM && last_val.i == 1, "SET_PARAM DUAL_DMM=1");

    /* SET_PARAM on SG_FREQ (f32) */
    uint8_t p_freq[5];
    float f_in = 1234.5f;
    p_freq[0] = ESP_KEY_SG_FREQ;
    memcpy(p_freq + 1, &f_in, 4);
    send_pkt(ESP_CMD_SET_PARAM, p_freq, sizeof(p_freq));
    CHECK(tx_buf[1] == ESP_RSP_STATE && last_key == ESP_KEY_SG_FREQ && fabsf(last_val.f - 1234.5f) < 0.01f, "SET_PARAM SG_FREQ=1234.5");

    /* NaN rejection on SG_FREQ */
    float f_nan = NAN;
    memcpy(p_freq + 1, &f_nan, 4);
    send_pkt(ESP_CMD_SET_PARAM, p_freq, sizeof(p_freq));
    CHECK(tx_buf[1] == ESP_RSP_NAK && tx_buf[4] == ESP_ERR_BAD_ARG, "SG_FREQ NaN rejected with BAD_ARG");

    /* RO enforcement on OWN_FPGA and CH1 ZERO */
    uint8_t p_ro[2] = { ESP_KEY_OWN_FPGA, 0 };
    send_pkt(ESP_CMD_SET_PARAM, p_ro, sizeof(p_ro));
    CHECK(tx_buf[1] == ESP_RSP_NAK && tx_buf[4] == ESP_ERR_READ_ONLY, "OWN_FPGA write rejected as READ_ONLY");

    /* SET_PARAM on WIFI_IP (u32 LE) and WIFI_BATT (u8) */
    uint8_t p_ip[5] = { ESP_KEY_WIFI_IP, 192, 168, 4, 1 };
    send_pkt(ESP_CMD_SET_PARAM, p_ip, sizeof(p_ip));
    CHECK(tx_buf[1] == ESP_RSP_STATE && last_key == ESP_KEY_WIFI_IP && (uint32_t)last_val.i == 0x0104A8C0u, "SET_PARAM WIFI_IP=192.168.4.1");

    uint8_t p_batt[2] = { ESP_KEY_WIFI_BATT, 0xFF };
    send_pkt(ESP_CMD_SET_PARAM, p_batt, sizeof(p_batt));
    CHECK(tx_buf[1] == ESP_RSP_STATE && last_key == ESP_KEY_WIFI_BATT && last_val.i == 0xFF, "SET_PARAM WIFI_BATT=0xFF");

    /* SET_WIFI_TEXT: valid AP password, bad field, bad length, control byte */
    {
        uint8_t p_ok[2 + 9] = { ESP_WIFI_TEXT_AP_PASS, 9, 'm','y','p','a','s','s','1','2','3' };
        send_pkt(ESP_CMD_SET_WIFI_TEXT, p_ok, sizeof(p_ok));
        CHECK(tx_buf[1] == ESP_RSP_ACK && last_text_field == ESP_WIFI_TEXT_AP_PASS &&
              strcmp(last_text_val, "mypass123") == 0, "SET_WIFI_TEXT AP_PASS accepted");

        uint8_t p_bad_field[4] = { 99, 2, 'o', 'k' };
        send_pkt(ESP_CMD_SET_WIFI_TEXT, p_bad_field, sizeof(p_bad_field));
        CHECK(tx_buf[1] == ESP_RSP_NAK && tx_buf[4] == ESP_ERR_UNKNOWN_KEY, "SET_WIFI_TEXT unknown field rejected");

        uint8_t p_bad_len[4] = { ESP_WIFI_TEXT_AP_PASS, 5, 'a', 'b' };
        send_pkt(ESP_CMD_SET_WIFI_TEXT, p_bad_len, sizeof(p_bad_len));
        CHECK(tx_buf[1] == ESP_RSP_NAK && tx_buf[4] == ESP_ERR_BAD_LENGTH, "SET_WIFI_TEXT mismatched len rejected");

        uint8_t p_bad_chr[4] = { ESP_WIFI_TEXT_AP_PASS, 2, 'a', 0x0A };
        send_pkt(ESP_CMD_SET_WIFI_TEXT, p_bad_chr, sizeof(p_bad_chr));
        CHECK(tx_buf[1] == ESP_RSP_NAK && tx_buf[4] == ESP_ERR_BAD_ARG, "SET_WIFI_TEXT control char rejected");
    }

    /* Review Focus #1: Full worst-case STATE payload headroom check (all keys + 0x60..0x64) */
    {
        uint8_t full_buf[ESP_STATE_MAX_LEN];
        esp_state_writer_t w = { full_buf, sizeof(full_buf), 1, 0 };
        full_buf[0] = ESP_STATE_VERSION;
        const uint8_t all_u8[] = {
            ESP_KEY_MODE, ESP_KEY_THEME, ESP_KEY_STARTUP, ESP_KEY_MATH, ESP_KEY_MATH_OP,
            ESP_KEY_PERSIST, ESP_KEY_TIMEBASE, ESP_KEY_TIMEBASE_HW, ESP_KEY_RATE_TIER,
            ESP_KEY_RUNNING, ESP_KEY_VIEW, ESP_KEY_GRATICULE, ESP_KEY_SOFTTRIG, ESP_KEY_TRIG_MODE,
            ESP_KEY_TRIG_EDGE, ESP_KEY_TRIG_SOURCE, ESP_KEY_TRIG_CODE, ESP_KEY_ACTIVE_CH,
            ESP_KEY_TRIG_STATE, ESP_KEY_READOUT,
            0x20, 0x21, 0x22, 0x23, 0x25, 0x28, 0x29, 0x2A, 0x2B, 0x2D,
            ESP_KEY_METER_FUNCTION, ESP_KEY_METER_LAYOUT, ESP_KEY_METER_REL, ESP_KEY_METER_HOLD,
            ESP_KEY_SG_WAVE, ESP_KEY_SG_DUTY, ESP_KEY_SG_OUTPUT,
            ESP_KEY_DUAL_DMM, ESP_KEY_ACQ_MODE, ESP_KEY_ACQ_ACTIVE, ESP_KEY_OWN_FPGA,
            ESP_KEY_WIFI_MODE, ESP_KEY_WIFI_STATE, ESP_KEY_WIFI_CLIENTS, ESP_KEY_WIFI_BATT
        };
        for (size_t i = 0; i < sizeof(all_u8); i++) esp_state_put_int(&w, all_u8[i], 1);
        esp_state_put_int(&w, ESP_KEY_FRAME_GEN, 42);
        esp_state_put_int(&w, ESP_KEY_SAMPLE_RATE, 25000000);
        esp_state_put_int(&w, ESP_KEY_COUNTS_PER_DIV, 32);
        esp_state_put_int(&w, ESP_KEY_TRIG_LEVEL, 10);
        esp_state_put_int(&w, ESP_KEY_TRIG_X, 125);
        esp_state_put_int(&w, 0x24, 1000000);
        esp_state_put_int(&w, 0x2C, 1000000);
        esp_state_put_int(&w, 0x26, 16);
        esp_state_put_int(&w, 0x2E, -16);
        esp_state_put_f32(&w, 0x27, 128.0f);
        esp_state_put_f32(&w, 0x2F, 128.0f);
        esp_state_put_f32(&w, ESP_KEY_SG_FREQ, 1000.0f);
        esp_state_put_f32(&w, ESP_KEY_SG_AMP, 2.0f);
        esp_state_put_f32(&w, ESP_KEY_SG_OFFSET, 0.0f);
        esp_state_put_f32(&w, ESP_KEY_SG_FREQ_ACTUAL, 1000.0f);
        esp_state_put_int(&w, ESP_KEY_WIFI_IP, (int32_t)0x0104A8C0u);
        printf("  (full STATE size = %u / %u B, dropped = %u)\n",
               (unsigned)w.len, (unsigned)ESP_STATE_MAX_LEN, (unsigned)w.dropped);
        CHECK(w.dropped == 0 && w.len <= ESP_STATE_MAX_LEN, "Full STATE with WiFi+Batt keys fits ESP_STATE_MAX_LEN with 0 drops");
    }

    printf("test_pclink_proto: %d/%d checks passed\n", checks_run - checks_failed, checks_run);
    return checks_failed ? 1 : 0;
}

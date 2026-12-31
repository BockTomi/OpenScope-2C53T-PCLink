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

    esp_comm_init();
    esp_comm_set_block_writer(capture_block);
    esp_comm_set_state_provider(test_state_provider);
    esp_comm_set_param_setter(test_param_setter);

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

    printf("test_pclink_proto: %d/%d checks passed\n", checks_run - checks_failed, checks_run);
    return checks_failed ? 1 : 0;
}

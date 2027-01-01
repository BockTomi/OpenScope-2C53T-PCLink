/*
 * Pure-C OpenScope-2C53T binary protocol codec (host side) for ESP32-S3.
 * Matches firmware/src/drivers/esp_comm.h (v1) and openscope/proto.py.
 */
#ifndef ESP_COMM_HOST_H
#define ESP_COMM_HOST_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define ECH_SYNC_BYTE          0xAAu
#define ECH_MAX_TX_PAYLOAD     256u
#define ECH_MAX_RX_PAYLOAD     2048u

/* Host -> Device commands */
#define ECH_CMD_PING           0x01u
#define ECH_CMD_STATUS         0x08u
#define ECH_CMD_BUTTON         0x0Au
#define ECH_CMD_GET_METER      0x21u
#define ECH_CMD_GET_WAVEFORM   0x22u
#define ECH_CMD_GET_STATE      0x23u
#define ECH_CMD_SET_MODE       0x24u
#define ECH_CMD_SET_PARAM      0x2Au
#define ECH_CMD_ACTION         0x2Bu
#define ECH_CMD_SET_WIFI_TEXT  0x2Cu

#define ECH_WIFI_TEXT_AP_PASS  1u
#define ECH_WIFI_TEXT_MAX_LEN  63u

/* Device -> Host responses */
#define ECH_RSP_ACK            0x81u
#define ECH_RSP_NAK            0x82u
#define ECH_RSP_DATA           0x83u
#define ECH_RSP_STATUS         0x85u
#define ECH_RSP_METER_FRAME    0x90u
#define ECH_RSP_WAVEFORM_FRAME 0x91u
#define ECH_RSP_STATE          0x92u

/* Selected STATE keys (matches esp_comm.h) */
#define ECH_KEY_MODE           0x01u
#define ECH_KEY_MATH           0x04u
#define ECH_KEY_MATH_OP        0x05u
#define ECH_KEY_PERSIST        0x06u
#define ECH_KEY_FRAME_GEN      0x07u
#define ECH_KEY_TIMEBASE       0x10u
#define ECH_KEY_TIMEBASE_HW    0x11u
#define ECH_KEY_SAMPLE_RATE    0x12u
#define ECH_KEY_RUNNING        0x14u
#define ECH_KEY_VIEW           0x15u
#define ECH_KEY_GRATICULE      0x16u
#define ECH_KEY_SOFTTRIG       0x17u
#define ECH_KEY_COUNTS_PER_DIV 0x18u
#define ECH_KEY_TRIG_MODE      0x19u
#define ECH_KEY_TRIG_EDGE      0x1Au
#define ECH_KEY_TRIG_SOURCE    0x1Bu
#define ECH_KEY_TRIG_LEVEL     0x1Cu
#define ECH_KEY_TRIG_X         0x1Du
#define ECH_KEY_ACTIVE_CH      0x1Fu

#define ECH_KEY_CH1_BASE       0x20u
#define ECH_KEY_CH2_BASE       0x28u
#define ECH_CH_OFF_ENABLED     0u
#define ECH_CH_OFF_VDIV        1u
#define ECH_CH_OFF_COUPLING    2u
#define ECH_CH_OFF_PROBE       3u
#define ECH_CH_OFF_UV_PER_DIV  4u
#define ECH_CH_OFF_POS         6u
#define ECH_CH_OFF_ZERO        7u

#define ECH_KEY_METER_FUNCTION 0x30u
#define ECH_KEY_METER_LAYOUT   0x31u
#define ECH_KEY_METER_REL      0x32u
#define ECH_KEY_METER_HOLD     0x33u

#define ECH_KEY_SG_WAVE        0x40u
#define ECH_KEY_SG_FREQ        0x41u
#define ECH_KEY_SG_AMP         0x42u
#define ECH_KEY_SG_OFFSET      0x43u
#define ECH_KEY_SG_DUTY        0x44u
#define ECH_KEY_SG_OUTPUT      0x45u
#define ECH_KEY_SG_FREQ_ACTUAL 0x46u

#define ECH_KEY_TRIG_STATE     0x51u
#define ECH_KEY_READOUT        0x52u
#define ECH_KEY_DUAL_DMM       0x53u
#define ECH_KEY_ACQ_MODE       0x54u
#define ECH_KEY_ACQ_ACTIVE     0x55u
#define ECH_KEY_OWN_FPGA       0x56u

#define ECH_KEY_WIFI_MODE      0x60u
#define ECH_KEY_WIFI_STATE     0x61u
#define ECH_KEY_WIFI_IP        0x62u
#define ECH_KEY_WIFI_CLIENTS   0x63u
#define ECH_KEY_WIFI_BATT      0x64u

#define ECH_WAVE_FLAG_SYNTHETIC 0x08u

typedef struct {
    uint8_t  cmd;
    uint16_t len;
    uint8_t  payload[ECH_MAX_RX_PAYLOAD];
} ech_frame_t;

typedef struct {
    uint8_t  buf[ECH_MAX_RX_PAYLOAD + 5u];
    size_t   len;
    uint32_t bad_checksum;
    uint32_t resyncs;
} ech_decoder_t;

typedef struct {
    uint8_t  proto_version;
    uint8_t  mode;
    uint8_t  battery_pct;
    uint8_t  flags;
    uint16_t battery_mv;
    uint32_t uptime_ms;
    uint32_t usb_tx_stalls;
    uint16_t usb_heals;
    char     fw_version[48];
} ech_status_t;

typedef struct {
    uint8_t  enabled;
    uint8_t  vdiv;
    uint8_t  coupling;
    uint8_t  probe;
    uint32_t uv_per_div;
    int16_t  pos;
    float    zero;
    bool     has_zero;
} ech_ch_state_t;

typedef struct {
    uint8_t        mode;
    uint8_t        math;
    uint8_t        math_op;
    uint8_t        persist;
    uint32_t       frame_gen;
    uint8_t        timebase;
    uint8_t        timebase_hw;
    uint32_t       sample_rate;
    uint8_t        running;
    uint8_t        view;
    uint8_t        graticule;
    uint8_t        softtrig;
    uint16_t       counts_per_div;
    uint8_t        trig_mode;
    uint8_t        trig_edge;
    uint8_t        trig_source;
    int16_t        trig_level;
    int32_t        trig_x;
    uint8_t        trig_state;
    uint8_t        readout;
    uint8_t        active_ch;
    ech_ch_state_t ch[2];
    uint8_t        meter_function;
    uint8_t        meter_layout;
    uint8_t        meter_rel;
    uint8_t        meter_hold;
    uint8_t        dual_dmm;
    uint8_t        acq_mode;
    uint8_t        acq_active;
    uint8_t        own_fpga;
    uint8_t        sg_wave;
    float          sg_freq;
    float          sg_amp;
    float          sg_offset;
    uint8_t        sg_duty;
    uint8_t        sg_output;
    float          sg_freq_actual;
    bool           has_wifi_keys;
    uint8_t        wifi_mode;
    uint8_t        wifi_state;
    uint32_t       wifi_ip;
    uint8_t        wifi_clients;
    uint8_t        wifi_batt;
} ech_state_t;

typedef struct {
    uint32_t update_count;
    float    value;
    int16_t  raw_bcd;
    uint8_t  decimal_pos;
    uint8_t  result_class;
    uint8_t  flags;
    uint8_t  submode;
    uint8_t  unit_variant;
    char     unit[16];
    char     display[24];
} ech_meter_t;

typedef struct {
    uint32_t frame_id;
    uint8_t  channel;
    uint8_t  flags;
    uint8_t  timebase_idx;
    uint8_t  vdiv_idx;
    uint16_t sample_count;
    uint32_t sample_rate_hz;
    uint32_t uv_per_div;
    uint16_t counts_per_div;
    uint16_t head_skip;
    const uint8_t *samples; /* points into caller's payload buffer */
} ech_waveform_t;

uint8_t ech_checksum(const uint8_t *data, size_t len);
size_t  ech_encode_frame(uint8_t cmd, const uint8_t *payload, uint16_t len,
                         uint8_t *out, size_t out_cap);

size_t ech_encode_set_param_u8(uint8_t key, uint8_t val, uint8_t *out, size_t out_cap);
size_t ech_encode_set_param_i16(uint8_t key, int16_t val, uint8_t *out, size_t out_cap);
size_t ech_encode_set_param_u32(uint8_t key, uint32_t val, uint8_t *out, size_t out_cap);
size_t ech_encode_set_param_i32(uint8_t key, int32_t val, uint8_t *out, size_t out_cap);
size_t ech_encode_set_param_f32(uint8_t key, float val, uint8_t *out, size_t out_cap);
size_t ech_encode_set_wifi_text(uint8_t field_id, const char *text, uint8_t *out, size_t out_cap);

void ech_decoder_init(ech_decoder_t *dec);
bool ech_decoder_feed(ech_decoder_t *dec, uint8_t byte, ech_frame_t *out_frame);

bool ech_parse_status(const uint8_t *p, uint16_t len, ech_status_t *out);
bool ech_parse_state(const uint8_t *p, uint16_t len, ech_state_t *out);
bool ech_parse_meter(const uint8_t *p, uint16_t len, ech_meter_t *out);
bool ech_parse_waveform(const uint8_t *p, uint16_t len, ech_waveform_t *out);

#endif /* ESP_COMM_HOST_H */

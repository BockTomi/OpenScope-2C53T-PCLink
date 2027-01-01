#include "esp_comm_host.h"

#include <math.h>
#include <string.h>

static uint16_t rd_u16_le(const uint8_t *p)
{
    return (uint16_t)p[0] | ((uint16_t)p[1] << 8);
}

static int16_t rd_i16_le(const uint8_t *p)
{
    return (int16_t)rd_u16_le(p);
}

static uint32_t rd_u32_le(const uint8_t *p)
{
    return (uint32_t)p[0]
         | ((uint32_t)p[1] << 8)
         | ((uint32_t)p[2] << 16)
         | ((uint32_t)p[3] << 24);
}

static float rd_f32_le(const uint8_t *p)
{
    float v = 0.0f;
    memcpy(&v, p, sizeof(v));
    return v;
}

uint8_t ech_checksum(const uint8_t *data, size_t len)
{
    uint8_t c = 0;
    for (size_t i = 0; i < len; i++) {
        c ^= data[i];
    }
    return c;
}

size_t ech_encode_frame(uint8_t cmd, const uint8_t *payload, uint16_t len,
                        uint8_t *out, size_t out_cap)
{
    if (len > ECH_MAX_TX_PAYLOAD || out_cap < (size_t)len + 5u) {
        return 0;
    }
    out[0] = ECH_SYNC_BYTE;
    out[1] = cmd;
    out[2] = (uint8_t)(len >> 8);
    out[3] = (uint8_t)(len & 0xFFu);
    if (len > 0 && payload != NULL) {
        memcpy(out + 4, payload, len);
    }
    out[4u + len] = ech_checksum(out + 1, (size_t)len + 3u);
    return (size_t)len + 5u;
}

size_t ech_encode_set_param_u8(uint8_t key, uint8_t val, uint8_t *out, size_t out_cap)
{
    uint8_t pl[2] = { key, val };
    return ech_encode_frame(ECH_CMD_SET_PARAM, pl, sizeof(pl), out, out_cap);
}

size_t ech_encode_set_param_i16(uint8_t key, int16_t val, uint8_t *out, size_t out_cap)
{
    uint8_t pl[3];
    pl[0] = key;
    pl[1] = (uint8_t)((uint16_t)val & 0xFFu);
    pl[2] = (uint8_t)(((uint16_t)val >> 8) & 0xFFu);
    return ech_encode_frame(ECH_CMD_SET_PARAM, pl, sizeof(pl), out, out_cap);
}

size_t ech_encode_set_param_u32(uint8_t key, uint32_t val, uint8_t *out, size_t out_cap)
{
    uint8_t pl[5];
    pl[0] = key;
    pl[1] = (uint8_t)(val & 0xFFu);
    pl[2] = (uint8_t)((val >> 8) & 0xFFu);
    pl[3] = (uint8_t)((val >> 16) & 0xFFu);
    pl[4] = (uint8_t)((val >> 24) & 0xFFu);
    return ech_encode_frame(ECH_CMD_SET_PARAM, pl, sizeof(pl), out, out_cap);
}

size_t ech_encode_set_param_i32(uint8_t key, int32_t val, uint8_t *out, size_t out_cap)
{
    return ech_encode_set_param_u32(key, (uint32_t)val, out, out_cap);
}

size_t ech_encode_set_param_f32(uint8_t key, float val, uint8_t *out, size_t out_cap)
{
    uint8_t pl[5];
    pl[0] = key;
    memcpy(pl + 1, &val, 4);
    return ech_encode_frame(ECH_CMD_SET_PARAM, pl, sizeof(pl), out, out_cap);
}

size_t ech_encode_set_wifi_text(uint8_t field_id, const char *text, uint8_t *out, size_t out_cap)
{
    if (!text) return 0;
    size_t slen = strlen(text);
    if (slen > ECH_WIFI_TEXT_MAX_LEN) return 0;
    uint8_t pl[2u + ECH_WIFI_TEXT_MAX_LEN];
    pl[0] = field_id;
    pl[1] = (uint8_t)slen;
    if (slen > 0) {
        memcpy(pl + 2, text, slen);
    }
    return ech_encode_frame(ECH_CMD_SET_WIFI_TEXT, pl, (uint16_t)(2u + slen), out, out_cap);
}

void ech_decoder_init(ech_decoder_t *dec)
{
    memset(dec, 0, sizeof(*dec));
}

static void dec_drop_front(ech_decoder_t *dec, size_t n)
{
    if (n >= dec->len) {
        dec->len = 0;
        return;
    }
    memmove(dec->buf, dec->buf + n, dec->len - n);
    dec->len -= n;
}

bool ech_decoder_feed(ech_decoder_t *dec, uint8_t byte, ech_frame_t *out_frame)
{
    if (dec->len >= sizeof(dec->buf)) {
        dec_drop_front(dec, 1);
        dec->resyncs++;
    }
    dec->buf[dec->len++] = byte;

    while (dec->len > 0) {
        /* Scan to next SYNC byte */
        size_t sync_pos = 0;
        while (sync_pos < dec->len && dec->buf[sync_pos] != ECH_SYNC_BYTE) {
            sync_pos++;
        }
        if (sync_pos > 0) {
            dec_drop_front(dec, sync_pos);
        }
        if (dec->len < 4u) {
            return false;
        }
        uint16_t plen = (uint16_t)(((uint16_t)dec->buf[2] << 8) | dec->buf[3]);
        if (plen > ECH_MAX_RX_PAYLOAD) {
            dec_drop_front(dec, 1);
            dec->resyncs++;
            continue;
        }
        size_t total = (size_t)plen + 5u;
        if (dec->len < total) {
            return false;
        }
        uint8_t expected = ech_checksum(dec->buf + 1, (size_t)plen + 3u);
        if (expected != dec->buf[total - 1u]) {
            dec->bad_checksum++;
            dec->resyncs++;
            dec_drop_front(dec, 1);
            continue;
        }
        if (out_frame != NULL) {
            out_frame->cmd = dec->buf[1];
            out_frame->len = plen;
            if (plen > 0) {
                memcpy(out_frame->payload, dec->buf + 4, plen);
            }
        }
        dec_drop_front(dec, total);
        return true;
    }
    return false;
}

bool ech_parse_status(const uint8_t *p, uint16_t len, ech_status_t *out)
{
    if (len < 17u || p[0] != 1u) {
        return false;
    }
    uint8_t fw_len = p[16];
    if ((uint16_t)(17u + fw_len) != len) {
        return false;
    }
    memset(out, 0, sizeof(*out));
    out->proto_version = p[0];
    out->mode = p[1];
    out->battery_pct = p[2];
    out->flags = p[3];
    out->battery_mv = rd_u16_le(p + 4);
    out->uptime_ms = rd_u32_le(p + 6);
    out->usb_tx_stalls = rd_u32_le(p + 10);
    out->usb_heals = rd_u16_le(p + 14);
    size_t copy_n = fw_len < sizeof(out->fw_version) - 1u ? fw_len : sizeof(out->fw_version) - 1u;
    memcpy(out->fw_version, p + 17, copy_n);
    out->fw_version[copy_n] = '\0';
    return true;
}

bool ech_parse_state(const uint8_t *p, uint16_t len, ech_state_t *out)
{
    if (len < 1u || p[0] != 1u) {
        return false;
    }
    memset(out, 0, sizeof(*out));
    out->counts_per_div = 32u;
    out->trig_x = 125;
    out->ch[0].zero = 128.0f;
    out->ch[1].zero = 128.0f;
    out->wifi_batt = 0xFFu;

    size_t pos = 1u;
    while (pos < len) {
        if (pos + 2u > len) {
            return false;
        }
        uint8_t key = p[pos];
        uint8_t vlen = p[pos + 1u];
        pos += 2u;
        if (pos + vlen > len) {
            return false;
        }
        const uint8_t *v = p + pos;
        pos += vlen;

        if (key >= ECH_KEY_CH1_BASE && key < ECH_KEY_CH2_BASE + 8u) {
            uint8_t ch = (key >= ECH_KEY_CH2_BASE) ? 1u : 0u;
            uint8_t off = (uint8_t)(key - (ch ? ECH_KEY_CH2_BASE : ECH_KEY_CH1_BASE));
            if (off == ECH_CH_OFF_ENABLED && vlen == 1u) out->ch[ch].enabled = v[0];
            else if (off == ECH_CH_OFF_VDIV && vlen == 1u) out->ch[ch].vdiv = v[0];
            else if (off == ECH_CH_OFF_COUPLING && vlen == 1u) out->ch[ch].coupling = v[0];
            else if (off == ECH_CH_OFF_PROBE && vlen == 1u) out->ch[ch].probe = v[0];
            else if (off == ECH_CH_OFF_UV_PER_DIV && vlen == 4u) out->ch[ch].uv_per_div = rd_u32_le(v);
            else if (off == ECH_CH_OFF_POS && vlen == 2u) out->ch[ch].pos = rd_i16_le(v);
            else if (off == ECH_CH_OFF_ZERO && vlen == 4u) {
                float fz = rd_f32_le(v);
                if (isfinite(fz)) {
                    out->ch[ch].zero = fz;
                    out->ch[ch].has_zero = true;
                }
            }
            continue;
        }

        switch (key) {
        case ECH_KEY_MODE:           if (vlen == 1u) out->mode = v[0]; break;
        case ECH_KEY_MATH:           if (vlen == 1u) out->math = v[0]; break;
        case ECH_KEY_MATH_OP:        if (vlen == 1u) out->math_op = v[0]; break;
        case ECH_KEY_PERSIST:        if (vlen == 1u) out->persist = v[0]; break;
        case ECH_KEY_FRAME_GEN:      if (vlen == 4u) out->frame_gen = rd_u32_le(v); break;
        case ECH_KEY_TIMEBASE:       if (vlen == 1u) out->timebase = v[0]; break;
        case ECH_KEY_TIMEBASE_HW:    if (vlen == 1u) out->timebase_hw = v[0]; break;
        case ECH_KEY_SAMPLE_RATE:    if (vlen == 4u) out->sample_rate = rd_u32_le(v); break;
        case ECH_KEY_RUNNING:        if (vlen == 1u) out->running = v[0]; break;
        case ECH_KEY_VIEW:           if (vlen == 1u) out->view = v[0]; break;
        case ECH_KEY_GRATICULE:      if (vlen == 1u) out->graticule = v[0]; break;
        case ECH_KEY_SOFTTRIG:       if (vlen == 1u) out->softtrig = v[0]; break;
        case ECH_KEY_COUNTS_PER_DIV: if (vlen == 2u) out->counts_per_div = rd_u16_le(v); break;
        case ECH_KEY_TRIG_MODE:      if (vlen == 1u) out->trig_mode = v[0]; break;
        case ECH_KEY_TRIG_EDGE:      if (vlen == 1u) out->trig_edge = v[0]; break;
        case ECH_KEY_TRIG_SOURCE:    if (vlen == 1u) out->trig_source = v[0]; break;
        case ECH_KEY_TRIG_LEVEL:     if (vlen == 2u) out->trig_level = rd_i16_le(v); break;
        case ECH_KEY_TRIG_X:         if (vlen == 4u) out->trig_x = (int32_t)rd_u32_le(v); break;
        case ECH_KEY_TRIG_STATE:     if (vlen == 1u) out->trig_state = v[0]; break;
        case ECH_KEY_READOUT:        if (vlen == 1u) out->readout = v[0]; break;
        case ECH_KEY_ACTIVE_CH:      if (vlen == 1u) out->active_ch = v[0]; break;
        case ECH_KEY_METER_FUNCTION: if (vlen == 1u) out->meter_function = v[0]; break;
        case ECH_KEY_METER_LAYOUT:   if (vlen == 1u) out->meter_layout = v[0]; break;
        case ECH_KEY_METER_REL:      if (vlen == 1u) out->meter_rel = v[0]; break;
        case ECH_KEY_METER_HOLD:     if (vlen == 1u) out->meter_hold = v[0]; break;
        case ECH_KEY_SG_WAVE:        if (vlen == 1u) out->sg_wave = v[0]; break;
        case ECH_KEY_SG_FREQ:        if (vlen == 4u) { float f = rd_f32_le(v); if (isfinite(f)) out->sg_freq = f; } break;
        case ECH_KEY_SG_AMP:         if (vlen == 4u) { float f = rd_f32_le(v); if (isfinite(f)) out->sg_amp = f; } break;
        case ECH_KEY_SG_OFFSET:      if (vlen == 4u) { float f = rd_f32_le(v); if (isfinite(f)) out->sg_offset = f; } break;
        case ECH_KEY_SG_DUTY:        if (vlen == 1u) out->sg_duty = v[0]; break;
        case ECH_KEY_SG_OUTPUT:      if (vlen == 1u) out->sg_output = v[0]; break;
        case ECH_KEY_SG_FREQ_ACTUAL: if (vlen == 4u) { float f = rd_f32_le(v); if (isfinite(f)) out->sg_freq_actual = f; } break;
        case ECH_KEY_DUAL_DMM:       if (vlen == 1u) out->dual_dmm = v[0]; break;
        case ECH_KEY_ACQ_MODE:       if (vlen == 1u) out->acq_mode = v[0]; break;
        case ECH_KEY_ACQ_ACTIVE:     if (vlen == 1u) out->acq_active = v[0]; break;
        case ECH_KEY_OWN_FPGA:       if (vlen == 1u) out->own_fpga = v[0]; break;
        case ECH_KEY_WIFI_MODE:      if (vlen == 1u) { out->wifi_mode = v[0]; out->has_wifi_keys = true; } break;
        case ECH_KEY_WIFI_STATE:     if (vlen == 1u) { out->wifi_state = v[0]; out->has_wifi_keys = true; } break;
        case ECH_KEY_WIFI_IP:        if (vlen == 4u) { out->wifi_ip = rd_u32_le(v); out->has_wifi_keys = true; } break;
        case ECH_KEY_WIFI_CLIENTS:   if (vlen == 1u) { out->wifi_clients = v[0]; out->has_wifi_keys = true; } break;
        case ECH_KEY_WIFI_BATT:      if (vlen == 1u) { out->wifi_batt = v[0]; out->has_wifi_keys = true; } break;
        default: break;
        }
    }
    return true;
}

bool ech_parse_meter(const uint8_t *p, uint16_t len, ech_meter_t *out)
{
    if (len < 17u) {
        return false;
    }
    uint8_t unit_len = p[15];
    size_t pos = 16u + unit_len;
    if (pos >= len) {
        return false;
    }
    uint8_t disp_len = p[pos];
    if (pos + 1u + disp_len != len) {
        return false;
    }
    memset(out, 0, sizeof(*out));
    out->update_count = rd_u32_le(p + 0);
    out->value = rd_f32_le(p + 4);
    out->raw_bcd = rd_i16_le(p + 8);
    out->decimal_pos = p[10];
    out->result_class = p[11];
    out->flags = p[12];
    out->submode = p[13];
    out->unit_variant = p[14];

    size_t ucopy = unit_len < sizeof(out->unit) - 1u ? unit_len : sizeof(out->unit) - 1u;
    memcpy(out->unit, p + 16, ucopy);
    out->unit[ucopy] = '\0';

    size_t dcopy = disp_len < sizeof(out->display) - 1u ? disp_len : sizeof(out->display) - 1u;
    memcpy(out->display, p + pos + 1u, dcopy);
    out->display[dcopy] = '\0';
    return true;
}

bool ech_parse_waveform(const uint8_t *p, uint16_t len, ech_waveform_t *out)
{
    if (len < 24u) {
        return false;
    }
    uint32_t fid = rd_u32_le(p + 0);
    uint8_t ch = p[4];
    uint8_t flags = p[5];
    uint16_t count = rd_u16_le(p + 8);
    uint16_t hlen = rd_u16_le(p + 10);
    if (fid == 0u || ch > 1u || (flags & ECH_WAVE_FLAG_SYNTHETIC) || hlen < 24u) {
        return false;
    }
    if ((uint32_t)hlen + (uint32_t)count != len) {
        return false;
    }
    out->frame_id = fid;
    out->channel = ch;
    out->flags = flags;
    out->timebase_idx = p[6];
    out->vdiv_idx = p[7];
    out->sample_count = count;
    out->sample_rate_hz = rd_u32_le(p + 12);
    out->uv_per_div = rd_u32_le(p + 16);
    out->counts_per_div = rd_u16_le(p + 20);
    out->head_skip = rd_u16_le(p + 22);
    out->samples = p + hlen;
    return true;
}

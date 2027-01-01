#include "bridge_sync.h"

#include <stdio.h>
#include <string.h>

void bridge_sync_init(bridge_sync_t *s, uint8_t initial_mode)
{
    memset(s, 0, sizeof(*s));
    s->local_mode = (initial_mode <= BRIDGE_WIFI_MODE_STA) ? initial_mode : BRIDGE_WIFI_MODE_AUTO;
    s->last_synced_mode = s->local_mode;
    s->wifi_batt = BRIDGE_BATT_UNKNOWN;
}

void bridge_sync_on_usb_connect(bridge_sync_t *s, bool scope_has_wifi_keys)
{
    s->scope_has_wifi_keys = scope_has_wifi_keys;
    s->attached = true;
    if (scope_has_wifi_keys) {
        /* ESP32 NVS is persistent source of truth on attach: push immediately */
        s->mode_push_pending = true;
        s->status_push_pending = true;
    } else {
        s->mode_push_pending = false;
        s->status_push_pending = false;
    }
}

void bridge_sync_on_usb_disconnect(bridge_sync_t *s)
{
    s->attached = false;
    s->scope_has_wifi_keys = false;
    s->mode_push_pending = false;
    s->status_push_pending = false;
}

void bridge_sync_on_local_mode_change(bridge_sync_t *s, uint8_t new_mode)
{
    if (new_mode > BRIDGE_WIFI_MODE_STA) return;
    s->local_mode = new_mode;
    s->last_synced_mode = new_mode;
    if (s->attached && s->scope_has_wifi_keys) {
        s->mode_push_pending = true;
    }
}

void bridge_sync_on_wifi_status_change(bridge_sync_t *s, uint8_t wifi_state,
                                       uint32_t ip_le, uint8_t clients, uint8_t batt_pct)
{
    bool changed = (s->wifi_state != wifi_state) ||
                   (s->wifi_ip != ip_le) ||
                   (s->wifi_clients != clients) ||
                   (s->wifi_batt != batt_pct);
    s->wifi_state = wifi_state;
    s->wifi_ip = ip_le;
    s->wifi_clients = clients;
    s->wifi_batt = batt_pct;
    if (changed && s->attached && s->scope_has_wifi_keys) {
        s->status_push_pending = true;
    }
}

bridge_sync_action_t bridge_sync_on_scope_state(bridge_sync_t *s, uint8_t scope_wifi_mode,
                                                uint32_t now_ms)
{
    bridge_sync_action_t a;
    memset(&a, 0, sizeof(a));
    if (!s->attached || !s->scope_has_wifi_keys) {
        return a;
    }

    if (s->mode_push_pending) {
        /* Local/NVS mode change has not been delivered to 2C53T yet — do not adopt stale scope mode */
        a.push_mode = true;
        a.push_status = s->status_push_pending ||
                        ((uint32_t)(now_ms - s->last_push_ms) >= BRIDGE_HEARTBEAT_MS);
        return a;
    }

    if (scope_wifi_mode <= BRIDGE_WIFI_MODE_STA && scope_wifi_mode != s->last_synced_mode) {
        /* User changed WiFi Mode in the 2C53T LCD menu */
        s->local_mode = scope_wifi_mode;
        s->last_synced_mode = scope_wifi_mode;
        a.adopt_mode_from_scope = true;
        a.new_mode = scope_wifi_mode;
    }

    if (s->status_push_pending || ((uint32_t)(now_ms - s->last_push_ms) >= BRIDGE_HEARTBEAT_MS)) {
        a.push_status = true;
    }
    return a;
}

void bridge_sync_mark_pushed(bridge_sync_t *s, uint8_t pushed_mode,
                             bool mode_ok, bool status_ok, uint32_t now_ms)
{
    if (mode_ok && s->local_mode == pushed_mode) {
        s->mode_push_pending = false;
    }
    if (status_ok) {
        s->status_push_pending = false;
        s->last_push_ms = now_ms;
    }
}

void wifi_cfg_defaults(wifi_cfg_t *cfg)
{
    memset(cfg, 0, sizeof(*cfg));
    cfg->mode = BRIDGE_WIFI_MODE_AUTO;
    strncpy(cfg->ap_pass, BRIDGE_DEFAULT_AP_PASS, sizeof(cfg->ap_pass) - 1u);
}

static void set_err(char *buf, size_t cap, const char *msg)
{
    if (buf && cap > 0) {
        snprintf(buf, cap, "%s", msg);
    }
}

static size_t safe_strnlen(const char *s, size_t max_len)
{
    size_t n = 0;
    while (n < max_len && s[n] != '\0') n++;
    return n;
}

bool wifi_cfg_validate_update(const wifi_cfg_t *cur, const wifi_cfg_update_t *req,
                              wifi_cfg_t *out, char *err_buf, size_t err_cap)
{
    if (!cur || !req || !out) {
        set_err(err_buf, err_cap, "internal null arg");
        return false;
    }
    if (req->mode < 0 || req->mode > (int)BRIDGE_WIFI_MODE_STA) {
        set_err(err_buf, err_cap, "invalid WiFi mode (must be 0..2)");
        return false;
    }
    size_t sta_ssid_len = safe_strnlen(req->sta_ssid, sizeof(req->sta_ssid));
    size_t sta_pass_len = safe_strnlen(req->sta_pass, sizeof(req->sta_pass));
    size_t ap_pass_len  = safe_strnlen(req->ap_pass, sizeof(req->ap_pass));

    if (req->has_sta_ssid && sta_ssid_len > 32u) {
        set_err(err_buf, err_cap, "STA SSID too long (max 32)");
        return false;
    }
    if (sta_pass_len > 63u) {
        set_err(err_buf, err_cap, "STA password too long (max 63)");
        return false;
    }
    if (ap_pass_len > 63u || (ap_pass_len > 0u && ap_pass_len < 8u)) {
        set_err(err_buf, err_cap, "AP password must be empty (keep) or 8..63 chars");
        return false;
    }

    *out = *cur;
    out->mode = (uint8_t)req->mode;

    if (req->has_sta_ssid) {
        memcpy(out->sta_ssid, req->sta_ssid, sta_ssid_len);
        out->sta_ssid[sta_ssid_len] = '\0';
    }

    if (req->clear_sta_pass) {
        out->sta_pass[0] = '\0';
    } else if (sta_pass_len > 0u) {
        memcpy(out->sta_pass, req->sta_pass, sta_pass_len);
        out->sta_pass[sta_pass_len] = '\0';
    }

    if (ap_pass_len >= 8u) {
        memcpy(out->ap_pass, req->ap_pass, ap_pass_len);
        out->ap_pass[ap_pass_len] = '\0';
    }
    set_err(err_buf, err_cap, "");
    return true;
}

uint8_t bridge_lipo_mv_to_pct(uint16_t batt_mv)
{
    /* Below 2.5V means no 1S Li-Po divider is connected (USB-only / floating pulldown) */
    if (batt_mv < 2500u) {
        return BRIDGE_BATT_UNKNOWN;
    }
    /* Piecewise linear 1S Li-Po discharge curve (mV -> %) */
    static const struct { uint16_t mv; uint8_t pct; } lut[] = {
        { 3200u,   0u },
        { 3500u,  10u },
        { 3680u,  25u },
        { 3780u,  50u },
        { 3870u,  70u },
        { 4000u,  85u },
        { 4150u,  98u },
        { 4200u, 100u },
    };
    if (batt_mv <= lut[0].mv) return 0u;
    size_t n = sizeof(lut) / sizeof(lut[0]);
    if (batt_mv >= lut[n - 1u].mv) return 100u;
    for (size_t i = 1u; i < n; i++) {
        if (batt_mv <= lut[i].mv) {
            uint32_t dv = (uint32_t)(lut[i].mv - lut[i - 1u].mv);
            uint32_t dp = (uint32_t)(lut[i].pct - lut[i - 1u].pct);
            uint32_t off = (uint32_t)(batt_mv - lut[i - 1u].mv);
            return (uint8_t)(lut[i - 1u].pct + (off * dp + dv / 2u) / dv);
        }
    }
    return 100u;
}

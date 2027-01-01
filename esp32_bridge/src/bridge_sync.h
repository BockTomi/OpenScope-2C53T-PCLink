/*
 * Pure-C 2C53T <-> ESP32-S3 WiFi sync state machine, WiFi config validation,
 * and 1S Li-Po battery voltage-to-percentage helper.
 */
#ifndef BRIDGE_SYNC_H
#define BRIDGE_SYNC_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define BRIDGE_WIFI_MODE_AUTO      0u
#define BRIDGE_WIFI_MODE_AP        1u
#define BRIDGE_WIFI_MODE_STA       2u

#define BRIDGE_WIFI_ST_OFF         0u
#define BRIDGE_WIFI_ST_AP          1u
#define BRIDGE_WIFI_ST_CONNECTING  2u
#define BRIDGE_WIFI_ST_STA         3u
#define BRIDGE_WIFI_ST_AP_FALLBACK 4u
#define BRIDGE_WIFI_ST_ERROR       5u

#define BRIDGE_BATT_UNKNOWN        0xFFu
#define BRIDGE_HEARTBEAT_MS        5000u
#define BRIDGE_AP_SSID             "OpenScope-2C53T"
#define BRIDGE_DEFAULT_AP_PASS     "openscope"

typedef struct {
    bool     scope_has_wifi_keys;
    bool     attached;
    uint8_t  local_mode;
    uint8_t  last_synced_mode;
    bool     mode_push_pending;
    bool     status_push_pending;
    uint8_t  wifi_state;
    uint32_t wifi_ip;
    uint8_t  wifi_clients;
    uint8_t  wifi_batt;
    uint32_t last_push_ms;
} bridge_sync_t;

typedef struct {
    bool    adopt_mode_from_scope;
    uint8_t new_mode;
    bool    push_mode;
    bool    push_status;
} bridge_sync_action_t;

typedef struct {
    uint8_t mode;
    char    sta_ssid[33];
    char    sta_pass[64];
    char    ap_pass[64];
} wifi_cfg_t;

typedef struct {
    int  mode;
    bool has_sta_ssid;
    char sta_ssid[33];
    char sta_pass[64];
    char ap_pass[64];
    bool clear_sta_pass;
} wifi_cfg_update_t;

void bridge_sync_init(bridge_sync_t *s, uint8_t initial_mode);
void bridge_sync_on_usb_connect(bridge_sync_t *s, bool scope_has_wifi_keys);
void bridge_sync_on_usb_disconnect(bridge_sync_t *s);
void bridge_sync_on_local_mode_change(bridge_sync_t *s, uint8_t new_mode);
void bridge_sync_on_wifi_status_change(bridge_sync_t *s, uint8_t wifi_state,
                                       uint32_t ip_le, uint8_t clients, uint8_t batt_pct);
bridge_sync_action_t bridge_sync_on_scope_state(bridge_sync_t *s, uint8_t scope_wifi_mode,
                                                uint32_t now_ms);
void bridge_sync_mark_pushed(bridge_sync_t *s, uint8_t pushed_mode,
                             bool mode_ok, bool status_ok, uint32_t now_ms);

void wifi_cfg_defaults(wifi_cfg_t *cfg);
bool wifi_cfg_validate_update(const wifi_cfg_t *cur, const wifi_cfg_update_t *req,
                              wifi_cfg_t *out, char *err_buf, size_t err_cap);

uint8_t bridge_lipo_mv_to_pct(uint16_t batt_mv);

#endif /* BRIDGE_SYNC_H */

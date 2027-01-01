/*
 * Core 1 Scope Poller & Command Dispatcher.
 * Owns all 2C53T USB CDC request/response transactions, feeds mobile WebSocket
 * clients with JSON state/meter snapshots + compact binary waveform frames,
 * and runs the two-way WiFi bridge sync with the 2C53T LCD menu.
 */
#ifndef SCOPE_POLLER_H
#define SCOPE_POLLER_H

#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef enum {
    SCOPE_CMD_SET_PARAM_U8 = 1,
    SCOPE_CMD_SET_PARAM_I16,
    SCOPE_CMD_SET_PARAM_U32,
    SCOPE_CMD_SET_PARAM_I32,
    SCOPE_CMD_SET_PARAM_F32,
    SCOPE_CMD_SET_MODE,
    SCOPE_CMD_BUTTON,
    SCOPE_CMD_ACTION,
} scope_cmd_kind_t;

typedef struct {
    scope_cmd_kind_t kind;
    uint8_t          key_or_id;
    int32_t          ival;
    float            fval;
} scope_cmd_t;

typedef void (*scope_on_json_cb_t)(const char *json, size_t len);
typedef void (*scope_on_wave_cb_t)(const uint8_t *bin, size_t len);
typedef void (*scope_on_mode_req_cb_t)(uint8_t new_wifi_mode);

typedef struct {
    uint8_t                initial_wifi_mode;
    scope_on_json_cb_t     on_json;
    scope_on_wave_cb_t     on_wave;
    scope_on_mode_req_cb_t on_mode_req;
} scope_poller_cfg_t;

esp_err_t scope_poller_start(const scope_poller_cfg_t *cfg);
void      scope_poller_set_ws_clients(uint8_t count);
void      scope_poller_notify_wifi(uint8_t mode, uint8_t state, uint32_t ip_le,
                                   uint8_t clients, uint8_t esp_batt_pct,
                                   uint16_t esp_batt_mv, const char *ap_pass,
                                   bool mode_changed_locally);
bool      scope_poller_enqueue_cmd(const scope_cmd_t *cmd);
size_t    scope_poller_get_snapshot_json(char *buf, size_t cap);

#endif /* SCOPE_POLLER_H */

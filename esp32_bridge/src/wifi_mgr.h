/*
 * ESP32-S3 WiFi Manager (Auto / AP / STA), NVS persistence, AP scan,
 * GPIO0 BOOT-button failsafe, and optional 1S Li-Po battery ADC reader (GPIO4).
 */
#ifndef WIFI_MGR_H
#define WIFI_MGR_H

#include "bridge_sync.h"
#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    uint8_t  mode;
    uint8_t  state;
    char     ip_str[20];
    char     ap_ssid[33];
    char     sta_ssid[33];
    bool     has_sta_pass;
    bool     has_ap_pass;
    int8_t   rssi;
    uint8_t  esp_batt_pct;
    uint16_t esp_batt_mv;
} wifi_public_info_t;

typedef void (*wifi_mgr_status_cb_t)(uint8_t mode, uint8_t state, uint32_t ip_le,
                                     uint8_t esp_batt_pct, uint16_t esp_batt_mv,
                                     const char *ap_pass, bool from_local_change);

esp_err_t wifi_mgr_start(wifi_mgr_status_cb_t cb);
uint8_t   wifi_mgr_get_mode(void);
bool      wifi_mgr_is_ap_active(void);
void      wifi_mgr_get_ap_pass(char *out, size_t cap);
void      wifi_mgr_set_mode(uint8_t mode, bool from_scope_menu);
bool      wifi_mgr_apply_config(const wifi_cfg_update_t *req, char *err_buf, size_t err_cap);
void      wifi_mgr_get_public_info(wifi_public_info_t *out);
size_t    wifi_mgr_scan_json(char *buf, size_t cap);

#endif /* WIFI_MGR_H */

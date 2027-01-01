#include "wifi_mgr.h"

#include "captive_dns.h"

#include "driver/gpio.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include "esp_adc/adc_oneshot.h"
#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"

#include <stdio.h>
#include <string.h>

static const char *TAG = "wifi_mgr";

#define NVS_NAMESPACE       "os_wifi"
#define BOOT_BTN_GPIO       GPIO_NUM_0
#define BATT_ADC_GPIO       GPIO_NUM_4
#define BATT_ADC_CHANNEL    ADC_CHANNEL_3  /* GPIO4 = ADC1_CH3 on ESP32-S3 (WiFi-safe!) */
#define AUTO_STA_TIMEOUT_MS 10000u
#define STA_RETRY_MS        15000u
#define BATT_POLL_MS        5000u

typedef struct {
    SemaphoreHandle_t    mutex;
    wifi_mgr_status_cb_t status_cb;
    wifi_cfg_t           cfg;

    esp_netif_t         *ap_netif;
    esp_netif_t         *sta_netif;

    uint8_t              state;
    uint32_t             ip_le;
    bool                 ap_active;
    bool                 sta_connected;
    bool                 scanning;
    uint32_t             sta_start_ms;
    uint32_t             sta_last_retry_ms;
    bool                 apply_pending;
    bool                 apply_from_local;

    /* Optional 1S Li-Po battery sense on GPIO4 (2x100k divider) */
    adc_oneshot_unit_handle_t adc_hdl;
    adc_cali_handle_t         adc_cali;
    bool                      adc_ready;
    uint8_t                   esp_batt_pct;
    uint16_t                  esp_batt_mv;
} wifi_mgr_t;

static wifi_mgr_t s_w;

static uint32_t now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000LL);
}

static void notify_cb(bool from_local)
{
    if (!s_w.status_cb) return;
    char ap_pw[64];
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    uint8_t m = s_w.cfg.mode;
    uint8_t st = s_w.state;
    uint32_t ip = s_w.ip_le;
    uint8_t bp = s_w.esp_batt_pct;
    uint16_t bm = s_w.esp_batt_mv;
    strncpy(ap_pw, s_w.cfg.ap_pass, sizeof(ap_pw) - 1u);
    ap_pw[sizeof(ap_pw) - 1u] = '\0';
    xSemaphoreGive(s_w.mutex);
    s_w.status_cb(m, st, ip, bp, bm, ap_pw, from_local);
}

static void nvs_load_cfg(wifi_cfg_t *cfg)
{
    wifi_cfg_defaults(cfg);
    nvs_handle_t h;
    if (nvs_open(NVS_NAMESPACE, NVS_READONLY, &h) != ESP_OK) {
        return;
    }
    uint8_t m = cfg->mode;
    if (nvs_get_u8(h, "mode", &m) == ESP_OK && m <= BRIDGE_WIFI_MODE_STA) {
        cfg->mode = m;
    }
    size_t len = sizeof(cfg->sta_ssid);
    (void)nvs_get_str(h, "sta_ssid", cfg->sta_ssid, &len);
    len = sizeof(cfg->sta_pass);
    (void)nvs_get_str(h, "sta_pass", cfg->sta_pass, &len);
    len = sizeof(cfg->ap_pass);
    char tmp[64];
    if (nvs_get_str(h, "ap_pass", tmp, &len) == ESP_OK && strlen(tmp) >= 8u) {
        strncpy(cfg->ap_pass, tmp, sizeof(cfg->ap_pass) - 1u);
        cfg->ap_pass[sizeof(cfg->ap_pass) - 1u] = '\0';
    }
    nvs_close(h);
}

static void nvs_save_cfg(const wifi_cfg_t *cfg)
{
    nvs_handle_t h;
    if (nvs_open(NVS_NAMESPACE, NVS_READWRITE, &h) != ESP_OK) {
        return;
    }
    (void)nvs_set_u8(h, "mode", cfg->mode);
    (void)nvs_set_str(h, "sta_ssid", cfg->sta_ssid);
    (void)nvs_set_str(h, "sta_pass", cfg->sta_pass);
    (void)nvs_set_str(h, "ap_pass", cfg->ap_pass);
    (void)nvs_commit(h);
    nvs_close(h);
}

static void init_battery_adc(void)
{
    adc_oneshot_unit_init_cfg_t unit_cfg = {
        .unit_id = ADC_UNIT_1,
        .ulp_mode = ADC_ULP_MODE_DISABLE,
    };
    if (adc_oneshot_new_unit(&unit_cfg, &s_w.adc_hdl) != ESP_OK) {
        return;
    }
    adc_oneshot_chan_cfg_t ch_cfg = {
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_oneshot_config_channel(s_w.adc_hdl, BATT_ADC_CHANNEL, &ch_cfg) != ESP_OK) {
        return;
    }
#if ADC_CALI_SCHEME_CURVE_FITTING_SUPPORTED
    adc_cali_curve_fitting_config_t cal_cfg = {
        .unit_id = ADC_UNIT_1,
        .chan = BATT_ADC_CHANNEL,
        .atten = ADC_ATTEN_DB_12,
        .bitwidth = ADC_BITWIDTH_DEFAULT,
    };
    if (adc_cali_create_scheme_curve_fitting(&cal_cfg, &s_w.adc_cali) != ESP_OK) {
        s_w.adc_cali = NULL;
    }
#endif
    s_w.adc_ready = true;
}

static int read_adc_mv_avg(int samples)
{
    int sum = 0;
    int valid = 0;
    for (int i = 0; i < samples; i++) {
        int raw = 0;
        if (adc_oneshot_read(s_w.adc_hdl, BATT_ADC_CHANNEL, &raw) == ESP_OK) {
            int mv = 0;
            if (s_w.adc_cali && adc_cali_raw_to_voltage(s_w.adc_cali, raw, &mv) == ESP_OK) {
                sum += mv;
            } else {
                sum += (raw * 3100) / 4095;
            }
            valid++;
        }
    }
    return valid > 0 ? (sum / valid) : 0;
}

/*
 * Two-step battery divider presence check on GPIO4 (ADC1_CH3):
 *  1) Brief internal pulldown (~45k): floating pin drops < 100 mV; a 1S Li-Po
 *     through 100k/100k divider stays > 500 mV.
 *  2) Switch back to high-Z (floating) and take 8x averaged unloaded reading * 2.
 */
static void sample_esp_battery(void)
{
    if (!s_w.adc_ready) return;

    /* Allow full settling even with an external 100 nF filter cap (tau = 5 ms) */
    gpio_set_pull_mode(BATT_ADC_GPIO, GPIO_PULLDOWN_ONLY);
    vTaskDelay(pdMS_TO_TICKS(15));
    int mv_pd = read_adc_mv_avg(4);

    gpio_set_pull_mode(BATT_ADC_GPIO, GPIO_FLOATING);
    vTaskDelay(pdMS_TO_TICKS(30));

    uint16_t batt_mv = 0;
    uint8_t batt_pct = BRIDGE_BATT_UNKNOWN;
    if (mv_pd >= 450) {
        int mv_hi = read_adc_mv_avg(8);
        batt_mv = (uint16_t)(mv_hi * 2);
        batt_pct = bridge_lipo_mv_to_pct(batt_mv);
    }

    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    bool changed = (s_w.esp_batt_pct != batt_pct);
    s_w.esp_batt_pct = batt_pct;
    s_w.esp_batt_mv = (batt_pct == BRIDGE_BATT_UNKNOWN) ? 0u : batt_mv;
    xSemaphoreGive(s_w.mutex);

    if (changed) {
        notify_cb(false);
    }
}

static void start_ap_mode(bool is_fallback)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    wifi_cfg_t cfg = s_w.cfg;
    xSemaphoreGive(s_w.mutex);

    wifi_config_t ap_cfg;
    memset(&ap_cfg, 0, sizeof(ap_cfg));
    strncpy((char *)ap_cfg.ap.ssid, BRIDGE_AP_SSID, sizeof(ap_cfg.ap.ssid) - 1u);
    ap_cfg.ap.ssid_len = (uint8_t)strlen(BRIDGE_AP_SSID);
    strncpy((char *)ap_cfg.ap.password, cfg.ap_pass, sizeof(ap_cfg.ap.password) - 1u);
    ap_cfg.ap.channel = 6;
    ap_cfg.ap.max_connection = 4;
    ap_cfg.ap.authmode = (strlen(cfg.ap_pass) >= 8u) ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;

    (void)esp_wifi_stop();
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_AP));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_AP, &ap_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());

    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    s_w.ap_active = true;
    s_w.sta_connected = false;
    s_w.state = is_fallback ? BRIDGE_WIFI_ST_AP_FALLBACK : BRIDGE_WIFI_ST_AP;
    s_w.ip_le = 0x0104A8C0u; /* 192.168.4.1 */
    xSemaphoreGive(s_w.mutex);

    captive_dns_set_enabled(true);
    ESP_LOGI(TAG, "AP active: SSID=%s IP=192.168.4.1 (%s)",
             BRIDGE_AP_SSID, is_fallback ? "fallback" : "forced");
    notify_cb(false);
}

static void start_sta_attempt(void)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    wifi_cfg_t cfg = s_w.cfg;
    xSemaphoreGive(s_w.mutex);

    if (cfg.sta_ssid[0] == '\0') {
        if (cfg.mode == BRIDGE_WIFI_MODE_AUTO) {
            start_ap_mode(false);
        } else {
            (void)esp_wifi_stop();
            captive_dns_set_enabled(false);
            xSemaphoreTake(s_w.mutex, portMAX_DELAY);
            s_w.ap_active = false;
            s_w.sta_connected = false;
            s_w.state = BRIDGE_WIFI_ST_ERROR;
            s_w.ip_le = 0;
            xSemaphoreGive(s_w.mutex);
            notify_cb(false);
        }
        return;
    }

    wifi_config_t sta_cfg;
    memset(&sta_cfg, 0, sizeof(sta_cfg));
    strncpy((char *)sta_cfg.sta.ssid, cfg.sta_ssid, sizeof(sta_cfg.sta.ssid) - 1u);
    strncpy((char *)sta_cfg.sta.password, cfg.sta_pass, sizeof(sta_cfg.sta.password) - 1u);
    sta_cfg.sta.threshold.authmode = (cfg.sta_pass[0] != '\0') ? WIFI_AUTH_WPA2_PSK : WIFI_AUTH_OPEN;

    captive_dns_set_enabled(false);
    (void)esp_wifi_stop();
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_set_config(WIFI_IF_STA, &sta_cfg));
    ESP_ERROR_CHECK(esp_wifi_start());

    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    s_w.ap_active = false;
    s_w.sta_connected = false;
    s_w.state = BRIDGE_WIFI_ST_CONNECTING;
    s_w.ip_le = 0;
    s_w.sta_start_ms = now_ms();
    s_w.sta_last_retry_ms = s_w.sta_start_ms;
    xSemaphoreGive(s_w.mutex);

    ESP_LOGI(TAG, "STA connecting to SSID=%s ...", cfg.sta_ssid);
    notify_cb(false);
}

static void apply_current_mode(bool from_local)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    uint8_t m = s_w.cfg.mode;
    xSemaphoreGive(s_w.mutex);

    if (from_local) {
        notify_cb(true);
    }

    if (m == BRIDGE_WIFI_MODE_AP) {
        start_ap_mode(false);
    } else {
        start_sta_attempt();
    }
}

static void wifi_event_handler(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    if (base == WIFI_EVENT) {
        if (id == WIFI_EVENT_STA_START) {
            xSemaphoreTake(s_w.mutex, portMAX_DELAY);
            bool do_conn = !s_w.scanning && !s_w.ap_active;
            xSemaphoreGive(s_w.mutex);
            if (do_conn) {
                (void)esp_wifi_connect();
            }
        } else if (id == WIFI_EVENT_STA_DISCONNECTED) {
            xSemaphoreTake(s_w.mutex, portMAX_DELAY);
            bool was_conn = s_w.sta_connected;
            s_w.sta_connected = false;
            if (!s_w.ap_active) {
                s_w.ip_le = 0;
                if (s_w.cfg.mode == BRIDGE_WIFI_MODE_STA) {
                    s_w.state = BRIDGE_WIFI_ST_ERROR;
                    s_w.sta_last_retry_ms = now_ms();
                } else if (was_conn) {
                    s_w.state = BRIDGE_WIFI_ST_CONNECTING;
                    s_w.sta_start_ms = now_ms();
                }
            }
            xSemaphoreGive(s_w.mutex);
            notify_cb(false);
        }
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *ev = (ip_event_got_ip_t *)data;
        xSemaphoreTake(s_w.mutex, portMAX_DELAY);
        s_w.sta_connected = true;
        s_w.ap_active = false;
        s_w.state = BRIDGE_WIFI_ST_STA;
        s_w.ip_le = ev->ip_info.ip.addr; /* already network-order IPv4 bytes = LE a|b<<8|c<<16|d<<24 */
        xSemaphoreGive(s_w.mutex);
        captive_dns_set_enabled(false);
        ESP_LOGI(TAG, "STA got IP: " IPSTR, IP2STR(&ev->ip_info.ip));
        notify_cb(false);
    }
}

static void wifi_mgr_task(void *arg)
{
    (void)arg;
    gpio_config_t btn = {
        .pin_bit_mask = (1ULL << BOOT_BTN_GPIO),
        .mode = GPIO_MODE_INPUT,
        .pull_up_en = GPIO_PULLUP_ENABLE,
        .pull_down_en = GPIO_PULLDOWN_DISABLE,
        .intr_type = GPIO_INTR_DISABLE,
    };
    gpio_config(&btn);

    bool btn_down = false;
    uint32_t btn_down_ms = 0;
    bool long_fired = false;
    uint32_t last_batt_ms = 0;

    while (true) {
        uint32_t t = now_ms();

        /* 1. Deferred mode/config apply */
        bool do_apply = false;
        bool from_local = false;
        xSemaphoreTake(s_w.mutex, portMAX_DELAY);
        if (s_w.apply_pending) {
            do_apply = true;
            from_local = s_w.apply_from_local;
            s_w.apply_pending = false;
        }
        uint8_t cur_mode = s_w.cfg.mode;
        uint8_t cur_st = s_w.state;
        uint32_t sta_start = s_w.sta_start_ms;
        uint32_t sta_retry = s_w.sta_last_retry_ms;
        bool has_ssid = (s_w.cfg.sta_ssid[0] != '\0');
        xSemaphoreGive(s_w.mutex);

        if (do_apply) {
            apply_current_mode(from_local);
        } else if (cur_mode == BRIDGE_WIFI_MODE_AUTO && cur_st == BRIDGE_WIFI_ST_CONNECTING &&
                   (uint32_t)(t - sta_start) >= AUTO_STA_TIMEOUT_MS) {
            ESP_LOGW(TAG, "Auto mode STA timeout (%u ms) -> AP fallback", AUTO_STA_TIMEOUT_MS);
            start_ap_mode(true);
        } else if (cur_mode == BRIDGE_WIFI_MODE_STA && cur_st == BRIDGE_WIFI_ST_ERROR &&
                   has_ssid && (uint32_t)(t - sta_retry) >= STA_RETRY_MS) {
            xSemaphoreTake(s_w.mutex, portMAX_DELAY);
            s_w.sta_last_retry_ms = t;
            s_w.state = BRIDGE_WIFI_ST_CONNECTING;
            xSemaphoreGive(s_w.mutex);
            (void)esp_wifi_connect();
            notify_cb(false);
        }

        /* 2. Physical BOOT button failsafe (GPIO0, active low) */
        bool pressed = (gpio_get_level(BOOT_BTN_GPIO) == 0);
        if (pressed && !btn_down) {
            btn_down = true;
            btn_down_ms = t;
            long_fired = false;
        } else if (pressed && btn_down && !long_fired && (uint32_t)(t - btn_down_ms) >= 5000u) {
            long_fired = true;
            ESP_LOGW(TAG, "BOOT held 5s -> Failsafe reset to AP (%s)", BRIDGE_DEFAULT_AP_PASS);
            xSemaphoreTake(s_w.mutex, portMAX_DELAY);
            s_w.cfg.mode = BRIDGE_WIFI_MODE_AP;
            strncpy(s_w.cfg.ap_pass, BRIDGE_DEFAULT_AP_PASS, sizeof(s_w.cfg.ap_pass) - 1u);
            nvs_save_cfg(&s_w.cfg);
            xSemaphoreGive(s_w.mutex);
            apply_current_mode(true);
        } else if (!pressed && btn_down) {
            uint32_t held = t - btn_down_ms;
            btn_down = false;
            if (!long_fired && held >= 50u && held < 1500u) {
                uint8_t next = (cur_mode == BRIDGE_WIFI_MODE_AP)
                               ? BRIDGE_WIFI_MODE_AUTO : BRIDGE_WIFI_MODE_AP;
                ESP_LOGI(TAG, "BOOT short press -> toggle WiFi mode to %u", next);
                wifi_mgr_set_mode(next, false);
            }
        }

        /* 3. Periodic ESP32 battery ADC check */
        if (last_batt_ms == 0 || (uint32_t)(t - last_batt_ms) >= BATT_POLL_MS) {
            sample_esp_battery();
            last_batt_ms = t;
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

esp_err_t wifi_mgr_start(wifi_mgr_status_cb_t cb)
{
    memset(&s_w, 0, sizeof(s_w));
    s_w.mutex = xSemaphoreCreateMutex();
    s_w.status_cb = cb;
    s_w.esp_batt_pct = BRIDGE_BATT_UNKNOWN;
    if (!s_w.mutex) return ESP_ERR_NO_MEM;

    nvs_load_cfg(&s_w.cfg);
    init_battery_adc();
    sample_esp_battery();

    s_w.ap_netif = esp_netif_create_default_wifi_ap();
    s_w.sta_netif = esp_netif_create_default_wifi_sta();

    wifi_init_config_t wcfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&wcfg));
    ESP_ERROR_CHECK(esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL));
    ESP_ERROR_CHECK(esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL));

    apply_current_mode(false);
    xTaskCreatePinnedToCore(wifi_mgr_task, "wifi_mgr", 4096, NULL, 5, NULL, 0);
    return ESP_OK;
}

uint8_t wifi_mgr_get_mode(void)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    uint8_t m = s_w.cfg.mode;
    xSemaphoreGive(s_w.mutex);
    return m;
}

bool wifi_mgr_is_ap_active(void)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    bool a = s_w.ap_active;
    xSemaphoreGive(s_w.mutex);
    return a;
}

void wifi_mgr_get_ap_pass(char *out, size_t cap)
{
    if (!out || cap == 0) return;
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    strncpy(out, s_w.cfg.ap_pass, cap - 1u);
    out[cap - 1u] = '\0';
    xSemaphoreGive(s_w.mutex);
}

void wifi_mgr_set_mode(uint8_t mode, bool from_scope_menu)
{
    if (mode > BRIDGE_WIFI_MODE_STA) return;
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    s_w.cfg.mode = mode;
    nvs_save_cfg(&s_w.cfg);
    s_w.apply_pending = true;
    s_w.apply_from_local = !from_scope_menu;
    xSemaphoreGive(s_w.mutex);
}

bool wifi_mgr_apply_config(const wifi_cfg_update_t *req, char *err_buf, size_t err_cap)
{
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    wifi_cfg_t updated;
    bool ok = wifi_cfg_validate_update(&s_w.cfg, req, &updated, err_buf, err_cap);
    if (ok) {
        s_w.cfg = updated;
        nvs_save_cfg(&s_w.cfg);
        s_w.apply_pending = true;
        s_w.apply_from_local = true;
    }
    xSemaphoreGive(s_w.mutex);
    return ok;
}

void wifi_mgr_get_public_info(wifi_public_info_t *out)
{
    memset(out, 0, sizeof(*out));
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    out->mode = s_w.cfg.mode;
    out->state = s_w.state;
    uint32_t ip = s_w.ip_le;
    strncpy(out->ap_ssid, BRIDGE_AP_SSID, sizeof(out->ap_ssid) - 1u);
    strncpy(out->sta_ssid, s_w.cfg.sta_ssid, sizeof(out->sta_ssid) - 1u);
    out->has_sta_pass = (s_w.cfg.sta_pass[0] != '\0');
    out->has_ap_pass  = (s_w.cfg.ap_pass[0] != '\0');
    out->esp_batt_pct = s_w.esp_batt_pct;
    out->esp_batt_mv  = s_w.esp_batt_mv;
    bool sta_ok = s_w.sta_connected;
    xSemaphoreGive(s_w.mutex);

    if (ip != 0u) {
        snprintf(out->ip_str, sizeof(out->ip_str), "%u.%u.%u.%u",
                 (unsigned)(ip & 0xFFu), (unsigned)((ip >> 8) & 0xFFu),
                 (unsigned)((ip >> 16) & 0xFFu), (unsigned)((ip >> 24) & 0xFFu));
    }
    if (sta_ok) {
        wifi_ap_record_t ap;
        if (esp_wifi_sta_get_ap_info(&ap) == ESP_OK) {
            out->rssi = ap.rssi;
        }
    }
}

size_t wifi_mgr_scan_json(char *buf, size_t cap)
{
    if (!buf || cap < 16u) return 0;

    /* Temporarily enable APSTA if in AP-only mode so scanning does not disconnect the phone */
    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    s_w.scanning = true;
    xSemaphoreGive(s_w.mutex);

    wifi_mode_t prev_mode = WIFI_MODE_NULL;
    esp_wifi_get_mode(&prev_mode);
    if (prev_mode == WIFI_MODE_AP) {
        (void)esp_wifi_set_mode(WIFI_MODE_APSTA);
    }

    wifi_scan_config_t sc;
    memset(&sc, 0, sizeof(sc));
    sc.show_hidden = false;
    esp_err_t err = esp_wifi_scan_start(&sc, true);

    uint16_t count = 15;
    wifi_ap_record_t recs[15];
    if (err == ESP_OK) {
        if (esp_wifi_scan_get_ap_records(&count, recs) != ESP_OK) count = 0;
    } else {
        ESP_LOGW(TAG, "esp_wifi_scan_start failed: %s", esp_err_to_name(err));
        count = 0;
    }
    ESP_LOGI(TAG, "WiFi scan completed: %u APs found", (unsigned)count);

    xSemaphoreTake(s_w.mutex, portMAX_DELAY);
    s_w.scanning = false;
    bool keep_ap = (prev_mode == WIFI_MODE_AP) && s_w.ap_active && !s_w.apply_pending;
    xSemaphoreGive(s_w.mutex);
    if (keep_ap) {
        (void)esp_wifi_set_mode(WIFI_MODE_AP);
    }

    size_t pos = (size_t)snprintf(buf, cap, "{\"networks\":[");
    bool first = true;
    for (uint16_t i = 0; i < count; i++) {
        const char *ssid = (const char *)recs[i].ssid;
        if (ssid[0] == '\0') continue;
        /* Skip duplicate SSIDs */
        bool dup = false;
        for (uint16_t j = 0; j < i; j++) {
            if (strcmp((const char *)recs[j].ssid, ssid) == 0) {
                dup = true;
                break;
            }
        }
        if (dup) continue;

        char esc[68];
        size_t e = 0;
        for (size_t k = 0; ssid[k] && e + 2u < sizeof(esc); k++) {
            if (ssid[k] == '"' || ssid[k] == '\\') esc[e++] = '\\';
            if ((unsigned char)ssid[k] >= 0x20u) esc[e++] = ssid[k];
        }
        esc[e] = '\0';

        int n = snprintf(buf + pos, cap - pos, "%s{\"ssid\":\"%s\",\"rssi\":%d,\"open\":%s}",
                         first ? "" : ",", esc, (int)recs[i].rssi,
                         (recs[i].authmode == WIFI_AUTH_OPEN) ? "true" : "false");
        if (n < 0 || pos + (size_t)n + 4u >= cap) break;
        pos += (size_t)n;
        first = false;
    }
    pos += (size_t)snprintf(buf + pos, cap - pos, "]}");
    return pos;
}

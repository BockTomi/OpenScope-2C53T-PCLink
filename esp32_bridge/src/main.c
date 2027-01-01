#include "captive_dns.h"
#include "mdns_responder.h"
#include "scope_poller.h"
#include "web_server.h"
#include "wifi_mgr.h"

#include "esp_event.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "nvs_flash.h"

static const char *TAG = "main";

static void on_wifi_status(uint8_t mode, uint8_t state, uint32_t ip_le,
                           uint8_t esp_batt_pct, uint16_t esp_batt_mv,
                           const char *ap_pass, bool from_local_change)
{
    scope_poller_notify_wifi(mode, state, ip_le, web_server_client_count(),
                             esp_batt_pct, esp_batt_mv, ap_pass, from_local_change);
    mdns_responder_set_ip(ip_le);
}

static void on_scope_mode_req(uint8_t new_wifi_mode)
{
    wifi_mgr_set_mode(new_wifi_mode, true);
}

static void on_ws_clients(uint8_t count)
{
    scope_poller_set_ws_clients(count);
}

void app_main(void)
{
    esp_err_t ret = nvs_flash_init();
    if (ret == ESP_ERR_NVS_NO_FREE_PAGES || ret == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        ret = nvs_flash_init();
    }
    ESP_ERROR_CHECK(ret);
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());

    ESP_ERROR_CHECK(captive_dns_start());
    ESP_ERROR_CHECK(mdns_responder_start("openscope"));
    ESP_ERROR_CHECK(wifi_mgr_start(on_wifi_status));

    scope_poller_cfg_t pcfg = {
        .initial_wifi_mode = wifi_mgr_get_mode(),
        .on_json = web_server_broadcast_text,
        .on_wave = web_server_broadcast_bin,
        .on_mode_req = on_scope_mode_req,
    };
    ESP_ERROR_CHECK(scope_poller_start(&pcfg));
    ESP_ERROR_CHECK(web_server_start(on_ws_clients));

    /* Push initial WiFi, AP password & battery snapshot to scope poller */
    wifi_public_info_t info;
    wifi_mgr_get_public_info(&info);
    char ap_pass[64];
    wifi_mgr_get_ap_pass(ap_pass, sizeof(ap_pass));
    uint32_t ip_le = wifi_mgr_is_ap_active() ? 0x0104A8C0u : 0u;
    mdns_responder_set_ip(ip_le);
    scope_poller_notify_wifi(info.mode, info.state, ip_le, 0,
                             info.esp_batt_pct, info.esp_batt_mv, ap_pass, false);

    ESP_LOGI(TAG, "OpenScope-2C53T ESP32-S3 WiFi Bridge booted (AP: OpenScope-2C53T / 192.168.4.1)");
}

/*
 * ESP-IDF HTTP + WebSocket Server for OpenScope-2C53T WiFi Bridge.
 * Serves embedded gzipped mobile Web UI, REST WiFi endpoints, captive portal
 * redirects, and non-blocking WebSocket broadcasts (up to 3 clients).
 */
#ifndef WEB_SERVER_H
#define WEB_SERVER_H

#include "esp_err.h"
#include <stddef.h>
#include <stdint.h>

typedef void (*web_on_clients_cb_t)(uint8_t count);

esp_err_t web_server_start(web_on_clients_cb_t on_clients);
void      web_server_broadcast_text(const char *json, size_t len);
void      web_server_broadcast_bin(const uint8_t *data, size_t len);
uint8_t   web_server_client_count(void);

#endif /* WEB_SERVER_H */

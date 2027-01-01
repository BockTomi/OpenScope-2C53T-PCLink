#include "web_server.h"

#include "bridge_sync.h"
#include "scope_poller.h"
#include "web_index_gz.h"
#include "wifi_mgr.h"

#include "cJSON.h"
#include "esp_http_server.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"

#include <math.h>
#include <stdatomic.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static const char *TAG = "web_srv";

#define MAX_WS_CLIENTS      3
#define MAX_INFLIGHT_ASYNC  6

static httpd_handle_t      s_httpd = NULL;
static SemaphoreHandle_t   s_cli_mux = NULL;
static int                 s_ws_fds[MAX_WS_CLIENTS];
static web_on_clients_cb_t s_on_clients = NULL;
static atomic_int          s_inflight = 0;

static uint8_t count_clients_locked(void)
{
    uint8_t n = 0;
    for (int i = 0; i < MAX_WS_CLIENTS; i++) {
        if (s_ws_fds[i] >= 0) n++;
    }
    return n;
}

static void add_ws_client(int fd)
{
    uint8_t cnt = 0;
    int evicted_fd = -1;
    xSemaphoreTake(s_cli_mux, portMAX_DELAY);
    for (int i = 0; i < MAX_WS_CLIENTS; i++) {
        if (s_ws_fds[i] == fd) {
            cnt = count_clients_locked();
            xSemaphoreGive(s_cli_mux);
            if (s_on_clients) s_on_clients(cnt);
            return;
        }
    }
    bool placed = false;
    for (int i = 0; i < MAX_WS_CLIENTS; i++) {
        if (s_ws_fds[i] < 0) {
            s_ws_fds[i] = fd;
            placed = true;
            break;
        }
    }
    if (!placed) {
        /* Evict oldest slot and close the stale socket outside the mutex */
        evicted_fd = s_ws_fds[0];
        s_ws_fds[0] = fd;
    }
    cnt = count_clients_locked();
    xSemaphoreGive(s_cli_mux);
    if (evicted_fd >= 0 && evicted_fd != fd && s_httpd) {
        (void)httpd_sess_trigger_close(s_httpd, evicted_fd);
    }
    if (s_on_clients) s_on_clients(cnt);
}

static void remove_ws_client(int fd)
{
    uint8_t cnt = 0;
    bool removed = false;
    xSemaphoreTake(s_cli_mux, portMAX_DELAY);
    for (int i = 0; i < MAX_WS_CLIENTS; i++) {
        if (s_ws_fds[i] == fd) {
            s_ws_fds[i] = -1;
            removed = true;
        }
    }
    cnt = count_clients_locked();
    xSemaphoreGive(s_cli_mux);
    if (removed && s_on_clients) s_on_clients(cnt);
}

uint8_t web_server_client_count(void)
{
    if (!s_cli_mux) return 0;
    xSemaphoreTake(s_cli_mux, portMAX_DELAY);
    uint8_t c = count_clients_locked();
    xSemaphoreGive(s_cli_mux);
    return c;
}

typedef struct {
    httpd_ws_type_t type;
    size_t          len;
    uint8_t         payload[];
} async_bcast_t;

static void async_bcast_work(void *arg)
{
    async_bcast_t *job = (async_bcast_t *)arg;
    if (!job || !s_httpd) {
        free(job);
        atomic_fetch_sub(&s_inflight, 1);
        return;
    }

    int fds[MAX_WS_CLIENTS];
    xSemaphoreTake(s_cli_mux, portMAX_DELAY);
    memcpy(fds, s_ws_fds, sizeof(fds));
    xSemaphoreGive(s_cli_mux);

    httpd_ws_frame_t pkt = {
        .final = true,
        .fragmented = false,
        .type = job->type,
        .payload = job->payload,
        .len = job->len,
    };

    for (int i = 0; i < MAX_WS_CLIENTS; i++) {
        if (fds[i] < 0) continue;
        if (httpd_ws_get_fd_info(s_httpd, fds[i]) != HTTPD_WS_CLIENT_WEBSOCKET) {
            remove_ws_client(fds[i]);
            continue;
        }
        if (httpd_ws_send_frame_async(s_httpd, fds[i], &pkt) != ESP_OK) {
            remove_ws_client(fds[i]);
        }
    }

    free(job);
    atomic_fetch_sub(&s_inflight, 1);
}

static void queue_broadcast(httpd_ws_type_t type, const uint8_t *data, size_t len)
{
    if (!s_httpd || !data || len == 0 || web_server_client_count() == 0) {
        return;
    }
    if (atomic_load(&s_inflight) >= MAX_INFLIGHT_ASYNC) {
        return; /* drop excess frame rather than stalling Core 1 USB poller */
    }
    async_bcast_t *job = (async_bcast_t *)malloc(sizeof(async_bcast_t) + len);
    if (!job) return;
    job->type = type;
    job->len = len;
    memcpy(job->payload, data, len);

    atomic_fetch_add(&s_inflight, 1);
    if (httpd_queue_work(s_httpd, async_bcast_work, job) != ESP_OK) {
        free(job);
        atomic_fetch_sub(&s_inflight, 1);
    }
}

void web_server_broadcast_text(const char *json, size_t len)
{
    queue_broadcast(HTTPD_WS_TYPE_TEXT, (const uint8_t *)json, len);
}

void web_server_broadcast_bin(const uint8_t *data, size_t len)
{
    queue_broadcast(HTTPD_WS_TYPE_BINARY, data, len);
}

static esp_err_t index_get_handler(httpd_req_t *req)
{
    httpd_resp_set_type(req, "text/html; charset=utf-8");
    httpd_resp_set_hdr(req, "Content-Encoding", "gzip");
    httpd_resp_set_hdr(req, "Cache-Control", "no-cache");
    httpd_resp_set_hdr(req, "Connection", "close");
    return httpd_resp_send(req, (const char *)WEB_INDEX_HTML_GZ, (ssize_t)sizeof(WEB_INDEX_HTML_GZ));
}

static esp_err_t favicon_get_handler(httpd_req_t *req)
{
    httpd_resp_set_status(req, "204 No Content");
    httpd_resp_set_hdr(req, "Connection", "close");
    return httpd_resp_send(req, NULL, 0);
}

static esp_err_t captive_redirect_handler(httpd_req_t *req)
{
    httpd_resp_set_status(req, "302 Found");
    httpd_resp_set_hdr(req, "Location", "http://192.168.4.1/");
    httpd_resp_set_hdr(req, "Connection", "close");
    return httpd_resp_send(req, NULL, 0);
}

static esp_err_t http_404_handler(httpd_req_t *req, httpd_err_code_t err)
{
    (void)err;
    if (wifi_mgr_is_ap_active()) {
        return captive_redirect_handler(req);
    }
    httpd_resp_set_hdr(req, "Connection", "close");
    httpd_resp_send_err(req, HTTPD_404_NOT_FOUND, "Not found");
    return ESP_OK;
}

static esp_err_t api_wifi_get_handler(httpd_req_t *req)
{
    wifi_public_info_t info;
    wifi_mgr_get_public_info(&info);

    cJSON *root = cJSON_CreateObject();
    cJSON_AddNumberToObject(root, "mode", info.mode);
    cJSON_AddNumberToObject(root, "state", info.state);
    cJSON_AddStringToObject(root, "ip", info.ip_str);
    cJSON_AddStringToObject(root, "ap_ssid", info.ap_ssid);
    cJSON_AddStringToObject(root, "sta_ssid", info.sta_ssid);
    cJSON_AddBoolToObject(root, "has_sta_pass", info.has_sta_pass);
    cJSON_AddBoolToObject(root, "has_ap_pass", info.has_ap_pass);
    cJSON_AddNumberToObject(root, "rssi", info.rssi);
    cJSON_AddNumberToObject(root, "esp_batt", info.esp_batt_pct);
    cJSON_AddNumberToObject(root, "esp_batt_mv", info.esp_batt_mv);

    char *txt = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    if (!txt) {
        return httpd_resp_send_500(req);
    }
    httpd_resp_set_type(req, "application/json");
    esp_err_t ret = httpd_resp_sendstr(req, txt);
    free(txt);
    return ret;
}

static esp_err_t api_wifi_post_handler(httpd_req_t *req)
{
    if (req->content_len <= 0 || req->content_len > 512) {
        httpd_resp_set_status(req, "400 Bad Request");
        httpd_resp_set_type(req, "application/json");
        return httpd_resp_sendstr(req, "{\"ok\":false,\"error\":\"invalid body size\"}");
    }
    char body[516];
    int total = 0;
    while (total < req->content_len) {
        int got = httpd_req_recv(req, body + total, (size_t)(req->content_len - total));
        if (got == HTTPD_SOCK_ERR_TIMEOUT) {
            continue;
        }
        if (got <= 0) {
            return ESP_FAIL;
        }
        total += got;
    }
    body[total] = '\0';

    cJSON *root = cJSON_Parse(body);
    if (!root) {
        httpd_resp_set_status(req, "400 Bad Request");
        httpd_resp_set_type(req, "application/json");
        return httpd_resp_sendstr(req, "{\"ok\":false,\"error\":\"invalid JSON\"}");
    }

    wifi_cfg_update_t upd;
    memset(&upd, 0, sizeof(upd));
    cJSON *jmode = cJSON_GetObjectItem(root, "mode");
    cJSON *jssid = cJSON_GetObjectItem(root, "sta_ssid");
    cJSON *jspw  = cJSON_GetObjectItem(root, "sta_pass");
    cJSON *japw  = cJSON_GetObjectItem(root, "ap_pass");
    cJSON *jclr  = cJSON_GetObjectItem(root, "clear_sta_pass");

    const char *len_err = NULL;
    upd.mode = cJSON_IsNumber(jmode) ? jmode->valueint : (int)wifi_mgr_get_mode();
    if (cJSON_IsString(jssid) && jssid->valuestring) {
        size_t n = strlen(jssid->valuestring);
        if (n > 32u) {
            len_err = "STA SSID too long (max 32)";
        } else {
            upd.has_sta_ssid = true;
            memcpy(upd.sta_ssid, jssid->valuestring, n + 1u);
        }
    }
    if (!len_err && cJSON_IsString(jspw) && jspw->valuestring) {
        size_t n = strlen(jspw->valuestring);
        if (n > 63u) {
            len_err = "STA password too long (max 63)";
        } else {
            memcpy(upd.sta_pass, jspw->valuestring, n + 1u);
        }
    }
    if (!len_err && cJSON_IsString(japw) && japw->valuestring) {
        size_t n = strlen(japw->valuestring);
        if (n > 63u) {
            len_err = "AP password too long (max 63)";
        } else {
            memcpy(upd.ap_pass, japw->valuestring, n + 1u);
        }
    }
    upd.clear_sta_pass = cJSON_IsBool(jclr) && cJSON_IsTrue(jclr);
    cJSON_Delete(root);

    httpd_resp_set_type(req, "application/json");
    if (len_err) {
        httpd_resp_set_status(req, "400 Bad Request");
        char resp[160];
        snprintf(resp, sizeof(resp), "{\"ok\":false,\"error\":\"%s\"}", len_err);
        return httpd_resp_sendstr(req, resp);
    }

    char err[96] = {0};
    bool ok = wifi_mgr_apply_config(&upd, err, sizeof(err));
    if (!ok) {
        httpd_resp_set_status(req, "400 Bad Request");
        char resp[160];
        snprintf(resp, sizeof(resp), "{\"ok\":false,\"error\":\"%s\"}", err);
        return httpd_resp_sendstr(req, resp);
    }
    return httpd_resp_sendstr(req, "{\"ok\":true}");
}

static esp_err_t api_wifi_scan_handler(httpd_req_t *req)
{
    char *buf = (char *)malloc(2048);
    if (!buf) return httpd_resp_send_500(req);
    size_t n = wifi_mgr_scan_json(buf, 2048);
    httpd_resp_set_type(req, "application/json");
    esp_err_t ret = httpd_resp_send(req, buf, (ssize_t)n);
    free(buf);
    return ret;
}

static void handle_ws_command(const char *txt)
{
    cJSON *root = cJSON_Parse(txt);
    if (!root) return;
    cJSON *jcmd = cJSON_GetObjectItem(root, "cmd");
    if (!cJSON_IsString(jcmd) || !jcmd->valuestring) {
        cJSON_Delete(root);
        return;
    }

    scope_cmd_t c;
    memset(&c, 0, sizeof(c));
    bool valid = false;

    if (strcmp(jcmd->valuestring, "set_param") == 0) {
        cJSON *jk = cJSON_GetObjectItem(root, "key");
        cJSON *jv = cJSON_GetObjectItem(root, "val");
        if (cJSON_IsNumber(jk) && cJSON_IsNumber(jv)) {
            uint8_t key = (uint8_t)jk->valueint;
            c.key_or_id = key;
            c.ival = jv->valueint;
            c.fval = (float)jv->valuedouble;
            if (key == 0x1Cu || key == 0x26u || key == 0x2Eu) c.kind = SCOPE_CMD_SET_PARAM_I16;
            else if (key == 0x1Du) c.kind = SCOPE_CMD_SET_PARAM_I32;
            else if (key == 0x41u || key == 0x42u || key == 0x43u) {
                if (!isfinite(c.fval)) {
                    cJSON_Delete(root);
                    return;
                }
                c.kind = SCOPE_CMD_SET_PARAM_F32;
            } else {
                c.kind = SCOPE_CMD_SET_PARAM_U8;
            }
            valid = true;
        }
    } else if (strcmp(jcmd->valuestring, "set_mode") == 0) {
        cJSON *jm = cJSON_GetObjectItem(root, "mode");
        if (cJSON_IsNumber(jm)) {
            c.kind = SCOPE_CMD_SET_MODE;
            c.ival = jm->valueint;
            valid = true;
        }
    } else if (strcmp(jcmd->valuestring, "button") == 0) {
        cJSON *jid = cJSON_GetObjectItem(root, "id");
        if (cJSON_IsNumber(jid)) {
            c.kind = SCOPE_CMD_BUTTON;
            c.key_or_id = (uint8_t)jid->valueint;
            valid = true;
        }
    } else if (strcmp(jcmd->valuestring, "action") == 0) {
        cJSON *ja = cJSON_GetObjectItem(root, "action");
        cJSON *jarg = cJSON_GetObjectItem(root, "arg");
        if (cJSON_IsNumber(ja)) {
            c.kind = SCOPE_CMD_ACTION;
            c.key_or_id = (uint8_t)ja->valueint;
            c.ival = cJSON_IsNumber(jarg) ? jarg->valueint : 0;
            valid = true;
        }
    }

    cJSON_Delete(root);
    if (valid) {
        (void)scope_poller_enqueue_cmd(&c);
    }
}

static esp_err_t ws_handler(httpd_req_t *req)
{
    int fd = httpd_req_to_sockfd(req);
    if (req->method == HTTP_GET) {
        add_ws_client(fd);
        /* Immediately push current snapshot to newly connected phone */
        char *snap = (char *)malloc(1600);
        if (snap) {
            size_t n = scope_poller_get_snapshot_json(snap, 1600);
            if (n > 0) {
                httpd_ws_frame_t pkt = {
                    .final = true,
                    .type = HTTPD_WS_TYPE_TEXT,
                    .payload = (uint8_t *)snap,
                    .len = n,
                };
                (void)httpd_ws_send_frame(req, &pkt);
            }
            free(snap);
        }
        return ESP_OK;
    }

    httpd_ws_frame_t frame;
    memset(&frame, 0, sizeof(frame));
    esp_err_t err = httpd_ws_recv_frame(req, &frame, 0);
    if (err != ESP_OK) {
        remove_ws_client(fd);
        return err;
    }
    if (frame.type == HTTPD_WS_TYPE_CLOSE) {
        remove_ws_client(fd);
        return ESP_OK;
    }
    if (frame.len == 0 || frame.len > 512) {
        return ESP_OK;
    }

    char buf[516];
    frame.payload = (uint8_t *)buf;
    err = httpd_ws_recv_frame(req, &frame, frame.len);
    if (err != ESP_OK) {
        remove_ws_client(fd);
        return err;
    }
    buf[frame.len] = '\0';

    if (frame.type == HTTPD_WS_TYPE_TEXT) {
        handle_ws_command(buf);
    }
    return ESP_OK;
}

static void on_sock_close(httpd_handle_t hd, int sockfd)
{
    (void)hd;
    remove_ws_client(sockfd);
    close(sockfd);
}

esp_err_t web_server_start(web_on_clients_cb_t on_clients)
{
    s_on_clients = on_clients;
    s_cli_mux = xSemaphoreCreateMutex();
    if (!s_cli_mux) return ESP_ERR_NO_MEM;
    for (int i = 0; i < MAX_WS_CLIENTS; i++) s_ws_fds[i] = -1;

    httpd_config_t cfg = HTTPD_DEFAULT_CONFIG();
    cfg.core_id = 0;
    /* Keep max_open_sockets well below CONFIG_LWIP_MAX_SOCKETS (16) minus internal
     * listen/ctrl/DNS/mDNS sockets (~5) so lru_purge_enable always triggers before ENFILE. */
    cfg.max_open_sockets = 9;
    cfg.lru_purge_enable = true;
    cfg.recv_wait_timeout = 5;
    cfg.send_wait_timeout = 5;
    cfg.max_uri_handlers = 12;
    cfg.stack_size = 8192;
    cfg.close_fn = on_sock_close;

    esp_err_t err = httpd_start(&s_httpd, &cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "httpd_start failed: %s", esp_err_to_name(err));
        return err;
    }

    static const httpd_uri_t uris[] = {
        { .uri = "/",                    .method = HTTP_GET,  .handler = index_get_handler },
        { .uri = "/favicon.ico",         .method = HTTP_GET,  .handler = favicon_get_handler },
        { .uri = "/api/wifi",            .method = HTTP_GET,  .handler = api_wifi_get_handler },
        { .uri = "/api/wifi",            .method = HTTP_POST, .handler = api_wifi_post_handler },
        { .uri = "/api/wifi/scan",       .method = HTTP_GET,  .handler = api_wifi_scan_handler },
        { .uri = "/ws",                  .method = HTTP_GET,  .handler = ws_handler, .is_websocket = true },
        { .uri = "/generate_204",        .method = HTTP_GET,  .handler = captive_redirect_handler },
        { .uri = "/hotspot-detect.html", .method = HTTP_GET,  .handler = captive_redirect_handler },
        { .uri = "/connecttest.txt",     .method = HTTP_GET,  .handler = captive_redirect_handler },
        { .uri = "/ncsi.txt",            .method = HTTP_GET,  .handler = captive_redirect_handler },
    };
    for (size_t i = 0; i < sizeof(uris) / sizeof(uris[0]); i++) {
        ESP_ERROR_CHECK(httpd_register_uri_handler(s_httpd, &uris[i]));
    }
    ESP_ERROR_CHECK(httpd_register_err_handler(s_httpd, HTTPD_404_NOT_FOUND, http_404_handler));

    ESP_LOGI(TAG, "HTTP/WS server started on Core 0 (embedded gzip UI: %u B)",
             (unsigned)sizeof(WEB_INDEX_HTML_GZ));
    return ESP_OK;
}

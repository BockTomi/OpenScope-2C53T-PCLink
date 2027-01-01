#include "captive_dns.h"

#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/sockets.h"

#include <string.h>

static const char *TAG = "cap_dns";
static volatile bool s_enabled = false;

static void dns_task(void *arg)
{
    (void)arg;
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sock < 0) {
        ESP_LOGE(TAG, "Failed to create UDP socket");
        vTaskDelete(NULL);
        return;
    }

    int opt = 1;
    setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &opt, sizeof(opt));

    struct sockaddr_in addr = {
        .sin_family = AF_INET,
        .sin_port = htons(53),
        .sin_addr.s_addr = htonl(INADDR_ANY),
    };
    if (bind(sock, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        ESP_LOGE(TAG, "Failed to bind UDP port 53");
        close(sock);
        vTaskDelete(NULL);
        return;
    }

    uint8_t buf[512];
    while (true) {
        struct sockaddr_in cli;
        socklen_t clilen = sizeof(cli);
        int len = recvfrom(sock, buf, sizeof(buf) - 16, 0, (struct sockaddr *)&cli, &clilen);
        if (len < 12 || !s_enabled) {
            continue;
        }
        /* Build standard DNS response: QR=1, AA=1, RCODE=0, ANCOUNT=1 */
        buf[2] = 0x84u;
        buf[3] = 0x00u;
        buf[6] = 0x00u;
        buf[7] = 0x01u; /* 1 answer */
        buf[8] = 0x00u; buf[9] = 0x00u;
        buf[10] = 0x00u; buf[11] = 0x00u;

        /* Append answer: pointer to QNAME (0xC00C), TYPE A, CLASS IN, TTL 60, RDLEN 4, 192.168.4.1 */
        const uint8_t ans[16] = {
            0xC0, 0x0C,
            0x00, 0x01,
            0x00, 0x01,
            0x00, 0x00, 0x00, 0x3C,
            0x00, 0x04,
            192, 168, 4, 1
        };
        memcpy(buf + len, ans, sizeof(ans));
        sendto(sock, buf, (size_t)len + sizeof(ans), 0, (struct sockaddr *)&cli, clilen);
    }
}

esp_err_t captive_dns_start(void)
{
    xTaskCreatePinnedToCore(dns_task, "cap_dns", 3072, NULL, 3, NULL, 0);
    return ESP_OK;
}

void captive_dns_set_enabled(bool enabled)
{
    s_enabled = enabled;
}

#include "mdns_responder.h"

#include <ctype.h>
#include <string.h>

static bool eq_ci(const char *a, const uint8_t *b, size_t n)
{
    for (size_t i = 0; i < n; i++) {
        if (tolower((unsigned char)a[i]) != tolower((unsigned char)b[i])) {
            return false;
        }
    }
    return a[n] == '\0';
}

/* Decode one DNS name starting at *off (supports pointer compression per RFC 1035).
 * Checks whether it equals "<host_label>.local" (case-insensitive). */
static bool parse_qname_matches(const uint8_t *pkt, size_t len, size_t *off,
                                const char *host_label)
{
    size_t pos = *off;
    size_t end_pos = 0;
    bool jumped = false;
    int jumps = 0;
    int label_idx = 0;
    bool match = true;

    while (pos < len) {
        uint8_t lab = pkt[pos];
        if (lab == 0u) {
            if (!jumped) end_pos = pos + 1u;
            *off = end_pos;
            return match && (label_idx == 2);
        }
        if ((lab & 0xC0u) == 0xC0u) {
            if (pos + 1u >= len || ++jumps > 8) return false;
            if (!jumped) end_pos = pos + 2u;
            jumped = true;
            pos = ((size_t)(lab & 0x3Fu) << 8) | pkt[pos + 1u];
            continue;
        }
        if ((lab & 0xC0u) != 0u || pos + 1u + lab > len) return false;
        const uint8_t *txt = pkt + pos + 1u;
        if (label_idx == 0) {
            if (!eq_ci(host_label, txt, lab)) match = false;
        } else if (label_idx == 1) {
            if (!eq_ci("local", txt, lab)) match = false;
        } else {
            match = false;
        }
        label_idx++;
        pos += 1u + lab;
    }
    return false;
}

bool mdns_query_matches_host(const uint8_t *pkt, size_t len, const char *host_label,
                             bool *want_unicast)
{
    if (want_unicast) *want_unicast = false;
    if (!pkt || !host_label || len < 12u) return false;

    uint16_t flags = (uint16_t)((pkt[2] << 8) | pkt[3]);
    if (flags & 0x8000u) return false; /* QR=1 -> response, ignore */
    uint16_t qdcount = (uint16_t)((pkt[4] << 8) | pkt[5]);
    if (qdcount == 0u || qdcount > 32u) return false;

    size_t pos = 12u;
    for (uint16_t q = 0; q < qdcount; q++) {
        bool hit = parse_qname_matches(pkt, len, &pos, host_label);
        if (pos + 4u > len) return false;
        uint16_t qtype  = (uint16_t)((pkt[pos] << 8) | pkt[pos + 1u]);
        uint16_t qclass = (uint16_t)((pkt[pos + 2u] << 8) | pkt[pos + 3u]);
        pos += 4u;
        if (hit && (qtype == 1u /* A */ || qtype == 255u /* ANY */) &&
            ((qclass & 0x7FFFu) == 1u /* IN */ || (qclass & 0x7FFFu) == 255u)) {
            if (want_unicast) *want_unicast = (qclass & 0x8000u) != 0u;
            return true;
        }
    }
    return false;
}

size_t mdns_build_a_response(const char *host_label, uint32_t ip_le,
                             uint8_t *out, size_t cap)
{
    if (!host_label || !out || ip_le == 0u) return 0;
    size_t hlen = strlen(host_label);
    if (hlen == 0u || hlen > 63u) return 0;

    /* 12 hdr + (1 + hlen) + (1 + 5 "local") + 1 NUL + 10 RR + 4 IPv4 */
    size_t need = 12u + 1u + hlen + 6u + 1u + 14u;
    if (cap < need) return 0;

    memset(out, 0, need);
    out[2] = 0x84u; /* QR=1, AA=1 */
    out[3] = 0x00u;
    out[7] = 0x01u; /* ANCOUNT = 1 */

    size_t p = 12u;
    out[p++] = (uint8_t)hlen;
    memcpy(out + p, host_label, hlen);
    p += hlen;
    out[p++] = 5u;
    memcpy(out + p, "local", 5);
    p += 5u;
    out[p++] = 0u;

    out[p++] = 0x00u; out[p++] = 0x01u; /* TYPE = A */
    out[p++] = 0x80u; out[p++] = 0x01u; /* CLASS = IN + cache-flush */
    out[p++] = 0x00u; out[p++] = 0x00u; out[p++] = 0x00u; out[p++] = 120u; /* TTL = 120s */
    out[p++] = 0x00u; out[p++] = 0x04u; /* RDLENGTH = 4 */
    out[p++] = (uint8_t)(ip_le & 0xFFu);
    out[p++] = (uint8_t)((ip_le >> 8) & 0xFFu);
    out[p++] = (uint8_t)((ip_le >> 16) & 0xFFu);
    out[p++] = (uint8_t)((ip_le >> 24) & 0xFFu);
    return p;
}

#ifdef ESP_PLATFORM
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "lwip/inet.h"
#include "lwip/sockets.h"
#include <stdatomic.h>

static const char *TAG = "mdns_resp";

static char             s_host[32] = "openscope";
static atomic_uint      s_ip_le = 0;
static atomic_bool      s_announce = false;

static void join_multicast(int sock, uint32_t if_ip_le)
{
    struct ip_mreq mreq;
    memset(&mreq, 0, sizeof(mreq));
    mreq.imr_multiaddr.s_addr = htonl(0xE00000FBu); /* 224.0.0.251 */
    mreq.imr_interface.s_addr = if_ip_le; /* network-order bytes == ip_le */
    (void)setsockopt(sock, IPPROTO_IP, IP_ADD_MEMBERSHIP, &mreq, sizeof(mreq));
    if (if_ip_le != 0u) {
        struct in_addr iface = { .s_addr = if_ip_le };
        (void)setsockopt(sock, IPPROTO_IP, IP_MULTICAST_IF, &iface, sizeof(iface));
    }
}

static void send_mcast_reply(int sock, uint32_t ip_le, const struct sockaddr_in *unicast_dst)
{
    uint8_t resp[128];
    size_t n = mdns_build_a_response(s_host, ip_le, resp, sizeof(resp));
    if (n == 0) return;

    struct sockaddr_in mcast;
    memset(&mcast, 0, sizeof(mcast));
    mcast.sin_family = AF_INET;
    mcast.sin_port = htons(5353);
    mcast.sin_addr.s_addr = htonl(0xE00000FBu);
    (void)sendto(sock, resp, n, 0, (const struct sockaddr *)&mcast, sizeof(mcast));

    if (unicast_dst) {
        (void)sendto(sock, resp, n, 0, (const struct sockaddr *)unicast_dst, sizeof(*unicast_dst));
    }
}

static void mdns_task(void *arg)
{
    (void)arg;
    int sock = socket(AF_INET, SOCK_DGRAM, IPPROTO_UDP);
    if (sock < 0) {
        ESP_LOGE(TAG, "socket failed");
        vTaskDelete(NULL);
        return;
    }

    int one = 1;
    (void)setsockopt(sock, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
    uint8_t ttl = 255;
    (void)setsockopt(sock, IPPROTO_IP, IP_MULTICAST_TTL, &ttl, sizeof(ttl));
    struct timeval tv = { .tv_sec = 0, .tv_usec = 250000 };
    (void)setsockopt(sock, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));

    struct sockaddr_in addr;
    memset(&addr, 0, sizeof(addr));
    addr.sin_family = AF_INET;
    addr.sin_port = htons(5353);
    addr.sin_addr.s_addr = htonl(INADDR_ANY);
    if (bind(sock, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        ESP_LOGE(TAG, "bind 5353 failed");
        close(sock);
        vTaskDelete(NULL);
        return;
    }
    join_multicast(sock, 0);
    ESP_LOGI(TAG, "mDNS responder listening on 224.0.0.251:5353 (%s.local)", s_host);

    uint8_t rx[512];
    uint32_t last_ip = 0;
    while (true) {
        uint32_t ip = atomic_load(&s_ip_le);
        if (ip != last_ip && ip != 0u) {
            last_ip = ip;
            join_multicast(sock, ip);
            send_mcast_reply(sock, ip, NULL);
        }
        if (atomic_exchange(&s_announce, false) && ip != 0u) {
            join_multicast(sock, ip);
            send_mcast_reply(sock, ip, NULL);
        }

        struct sockaddr_in src;
        socklen_t slen = sizeof(src);
        int r = recvfrom(sock, rx, sizeof(rx), 0, (struct sockaddr *)&src, &slen);
        if (r >= 12 && ip != 0u) {
            bool want_u = false;
            if (mdns_query_matches_host(rx, (size_t)r, s_host, &want_u)) {
                send_mcast_reply(sock, ip, want_u ? &src : NULL);
            }
        }
    }
}

esp_err_t mdns_responder_start(const char *host_label)
{
    if (host_label && host_label[0]) {
        strncpy(s_host, host_label, sizeof(s_host) - 1u);
        s_host[sizeof(s_host) - 1u] = '\0';
    }
    xTaskCreatePinnedToCore(mdns_task, "mdns_resp", 3072, NULL, 4, NULL, 0);
    return ESP_OK;
}

void mdns_responder_set_ip(uint32_t ip_le)
{
    atomic_store(&s_ip_le, ip_le);
    if (ip_le != 0u) {
        atomic_store(&s_announce, true);
    }
}
#endif

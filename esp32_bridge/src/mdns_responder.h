/*
 * Lightweight zero-dependency RFC 6762 mDNS responder for openscope.local.
 * Pure-C query/reply helpers are host-tested in tests/test_bridge_host.c.
 */
#ifndef MDNS_RESPONDER_H
#define MDNS_RESPONDER_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

/* Pure-C helpers (host-testable without ESP-IDF) */
bool   mdns_query_matches_host(const uint8_t *pkt, size_t len, const char *host_label,
                               bool *want_unicast);
size_t mdns_build_a_response(const char *host_label, uint32_t ip_le,
                             uint8_t *out, size_t cap);

#ifdef ESP_PLATFORM
#include "esp_err.h"
esp_err_t mdns_responder_start(const char *host_label);
void      mdns_responder_set_ip(uint32_t ip_le);
#endif

#endif /* MDNS_RESPONDER_H */

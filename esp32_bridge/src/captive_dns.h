/*
 * Lightweight Captive Portal DNS server (UDP port 53).
 * When enabled (AP / AP-Fallback mode), answers all standard A-record queries
 * with 192.168.4.1 so phones automatically prompt to open the Scope UI.
 */
#ifndef CAPTIVE_DNS_H
#define CAPTIVE_DNS_H

#include "esp_err.h"
#include <stdbool.h>

esp_err_t captive_dns_start(void);
void      captive_dns_set_enabled(bool enabled);

#endif /* CAPTIVE_DNS_H */

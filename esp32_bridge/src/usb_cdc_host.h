/*
 * Minimal ESP-IDF USB-OTG Host CDC-ACM driver targeting FNIRSI 2C53T
 * Artery AT32F403A VCP (VID 0x2E3C, PID 0x5740).
 *
 * Sends CDC SET_LINE_CODING (115200 8N1) and SET_CONTROL_LINE_STATE (DTR+RTS=1)
 * on enumeration, streams Bulk IN bytes via callback, and survives USB soft
 * reconnects (OpenScope CDC self-heal issue #39) and hotplug cleanly.
 */
#ifndef USB_CDC_HOST_H
#define USB_CDC_HOST_H

#include "esp_err.h"
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#define USB_CDC_TARGET_VID 0x2E3Cu
#define USB_CDC_TARGET_PID 0x5740u

typedef void (*usb_cdc_rx_cb_t)(const uint8_t *data, size_t len, void *ctx);
typedef void (*usb_cdc_conn_cb_t)(bool connected, void *ctx);

esp_err_t usb_cdc_host_start(usb_cdc_rx_cb_t rx_cb, usb_cdc_conn_cb_t conn_cb, void *ctx);
esp_err_t usb_cdc_host_write(const uint8_t *data, size_t len, uint32_t timeout_ms);
bool      usb_cdc_host_is_connected(void);

#endif /* USB_CDC_HOST_H */

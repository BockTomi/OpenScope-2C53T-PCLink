#include "usb_cdc_host.h"

#include "esp_log.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "usb/usb_helpers.h"
#include "usb/usb_host.h"
#include "usb/usb_types_ch9.h"

#include <string.h>

static const char *TAG = "usb_cdc";

#define USB_CDC_CTRL_TIMEOUT_MS 1000u
#define USB_CDC_RX_BUF_SIZE     512u
#define USB_CDC_TX_BUF_SIZE     512u

typedef struct {
    usb_host_client_handle_t client_hdl;
    usb_device_handle_t      dev_hdl;
    uint8_t                  dev_addr;
    bool                     open_pending;
    bool                     gone_pending;
    volatile bool            connected;

    int                      comm_intf;
    int                      data_intf;
    uint8_t                  ep_in;
    uint16_t                 ep_in_mps;
    uint8_t                  ep_out;
    uint16_t                 ep_out_mps;

    usb_transfer_t          *ctrl_xfer;
    usb_transfer_t          *in_xfer;
    usb_transfer_t          *out_xfer;
    volatile bool            ctrl_inflight;
    volatile bool            in_inflight;
    volatile bool            out_inflight;

    SemaphoreHandle_t        tx_mutex;
    SemaphoreHandle_t        tx_done;
    volatile usb_transfer_status_t last_ctrl_status;
    volatile usb_transfer_status_t last_tx_status;

    usb_cdc_rx_cb_t          rx_cb;
    usb_cdc_conn_cb_t        conn_cb;
    void                    *cb_ctx;
} cdc_ctx_t;

static cdc_ctx_t s_cdc;

static uint32_t cdc_now_ms(void)
{
    return (uint32_t)(esp_timer_get_time() / 1000LL);
}

static void ctrl_xfer_cb(usb_transfer_t *xfer)
{
    s_cdc.last_ctrl_status = xfer->status;
    s_cdc.ctrl_inflight = false;
}

static void tx_xfer_cb(usb_transfer_t *xfer)
{
    s_cdc.last_tx_status = xfer->status;
    s_cdc.out_inflight = false;
    xSemaphoreGive(s_cdc.tx_done);
}

static void rx_xfer_cb(usb_transfer_t *xfer)
{
    s_cdc.in_inflight = false;
    if (xfer->status == USB_TRANSFER_STATUS_COMPLETED && xfer->actual_num_bytes > 0) {
        if (s_cdc.rx_cb) {
            s_cdc.rx_cb(xfer->data_buffer, (size_t)xfer->actual_num_bytes, s_cdc.cb_ctx);
        }
    }
    if (s_cdc.connected && !s_cdc.gone_pending &&
        (xfer->status == USB_TRANSFER_STATUS_COMPLETED ||
         xfer->status == USB_TRANSFER_STATUS_TIMED_OUT)) {
        if (usb_host_transfer_submit(xfer) == ESP_OK) {
            s_cdc.in_inflight = true;
        }
    }
}

static esp_err_t send_cdc_ctrl(uint8_t bRequest, uint16_t wValue, uint16_t wIndex,
                               const uint8_t *data, uint16_t len)
{
    if (!s_cdc.ctrl_xfer || !s_cdc.dev_hdl || s_cdc.ctrl_inflight) {
        return ESP_ERR_INVALID_STATE;
    }
    if ((size_t)USB_SETUP_PACKET_SIZE + len > s_cdc.ctrl_xfer->data_buffer_size) {
        return ESP_ERR_INVALID_SIZE;
    }

    usb_setup_packet_t *setup = (usb_setup_packet_t *)s_cdc.ctrl_xfer->data_buffer;
    setup->bmRequestType = 0x21u; /* Host->Dev, Class, Interface */
    setup->bRequest = bRequest;
    setup->wValue = wValue;
    setup->wIndex = wIndex;
    setup->wLength = len;
    if (len > 0 && data != NULL) {
        memcpy(s_cdc.ctrl_xfer->data_buffer + USB_SETUP_PACKET_SIZE, data, len);
    }

    s_cdc.ctrl_xfer->device_handle = s_cdc.dev_hdl;
    s_cdc.ctrl_xfer->bEndpointAddress = 0;
    s_cdc.ctrl_xfer->num_bytes = USB_SETUP_PACKET_SIZE + len;
    s_cdc.ctrl_xfer->callback = ctrl_xfer_cb;
    s_cdc.ctrl_xfer->context = NULL;
    s_cdc.ctrl_xfer->timeout_ms = USB_CDC_CTRL_TIMEOUT_MS;

    s_cdc.ctrl_inflight = true;
    esp_err_t err = usb_host_transfer_submit_control(s_cdc.client_hdl, s_cdc.ctrl_xfer);
    if (err != ESP_OK) {
        s_cdc.ctrl_inflight = false;
        return err;
    }

    /* Pump usb_host_client_handle_events() here because we run on usb_client_task */
    uint32_t deadline = cdc_now_ms() + USB_CDC_CTRL_TIMEOUT_MS + 250u;
    while (s_cdc.ctrl_inflight) {
        usb_host_client_handle_events(s_cdc.client_hdl, pdMS_TO_TICKS(10));
        if ((int32_t)(deadline - cdc_now_ms()) <= 0) {
            break;
        }
    }
    if (s_cdc.ctrl_inflight) {
        return ESP_ERR_TIMEOUT;
    }
    return (s_cdc.last_ctrl_status == USB_TRANSFER_STATUS_COMPLETED) ? ESP_OK : ESP_FAIL;
}

static bool parse_cdc_descriptors(const usb_config_desc_t *cfg)
{
    s_cdc.comm_intf = -1;
    s_cdc.data_intf = -1;
    s_cdc.ep_in = 0;
    s_cdc.ep_out = 0;
    s_cdc.ep_in_mps = 64;
    s_cdc.ep_out_mps = 64;

    int cur_intf = -1;
    uint8_t cur_class = 0;
    int offset = 0;
    const usb_standard_desc_t *desc = (const usb_standard_desc_t *)cfg;

    while (desc != NULL) {
        if (desc->bDescriptorType == USB_B_DESCRIPTOR_TYPE_INTERFACE) {
            const usb_intf_desc_t *intf = (const usb_intf_desc_t *)desc;
            cur_intf = intf->bInterfaceNumber;
            cur_class = intf->bInterfaceClass;
            if (cur_class == USB_CLASS_COMM && s_cdc.comm_intf < 0) {
                s_cdc.comm_intf = cur_intf;
            } else if (cur_class == USB_CLASS_CDC_DATA && s_cdc.data_intf < 0) {
                s_cdc.data_intf = cur_intf;
            }
        } else if (desc->bDescriptorType == USB_B_DESCRIPTOR_TYPE_ENDPOINT) {
            const usb_ep_desc_t *ep = (const usb_ep_desc_t *)desc;
            uint8_t xfer_type = ep->bmAttributes & USB_BM_ATTRIBUTES_XFERTYPE_MASK;
            if (xfer_type == USB_BM_ATTRIBUTES_XFER_BULK &&
                (cur_class == USB_CLASS_CDC_DATA || cur_intf == s_cdc.data_intf)) {
                if (ep->bEndpointAddress & 0x80u) {
                    s_cdc.ep_in = ep->bEndpointAddress;
                    s_cdc.ep_in_mps = ep->wMaxPacketSize ? ep->wMaxPacketSize : 64u;
                } else {
                    s_cdc.ep_out = ep->bEndpointAddress;
                    s_cdc.ep_out_mps = ep->wMaxPacketSize ? ep->wMaxPacketSize : 64u;
                }
            }
        }
        desc = usb_parse_next_descriptor(desc, cfg->wTotalLength, &offset);
    }

    return (s_cdc.data_intf >= 0 && s_cdc.ep_in != 0 && s_cdc.ep_out != 0);
}

static void close_device(void)
{
    bool was_conn = s_cdc.connected;
    s_cdc.connected = false;
    s_cdc.gone_pending = false;

    /* Serialize with usb_cdc_host_write() so dev_hdl/out_xfer cannot race */
    bool locked = (s_cdc.tx_mutex != NULL) &&
                  (xSemaphoreTake(s_cdc.tx_mutex, pdMS_TO_TICKS(500)) == pdTRUE);

    if (s_cdc.dev_hdl != NULL) {
        if (s_cdc.ep_in) {
            usb_host_endpoint_halt(s_cdc.dev_hdl, s_cdc.ep_in);
            usb_host_endpoint_flush(s_cdc.dev_hdl, s_cdc.ep_in);
        }
        if (s_cdc.ep_out) {
            usb_host_endpoint_halt(s_cdc.dev_hdl, s_cdc.ep_out);
            usb_host_endpoint_flush(s_cdc.dev_hdl, s_cdc.ep_out);
        }
        /* Pump client events until all inflight callbacks complete */
        for (int i = 0; i < 50 && (s_cdc.in_inflight || s_cdc.out_inflight || s_cdc.ctrl_inflight); i++) {
            usb_host_client_handle_events(s_cdc.client_hdl, pdMS_TO_TICKS(10));
        }
        if (s_cdc.data_intf >= 0) {
            usb_host_interface_release(s_cdc.client_hdl, s_cdc.dev_hdl, (uint8_t)s_cdc.data_intf);
        }
        if (s_cdc.comm_intf >= 0 && s_cdc.comm_intf != s_cdc.data_intf) {
            usb_host_interface_release(s_cdc.client_hdl, s_cdc.dev_hdl, (uint8_t)s_cdc.comm_intf);
        }
        usb_host_device_close(s_cdc.client_hdl, s_cdc.dev_hdl);
        s_cdc.dev_hdl = NULL;
    }

    s_cdc.comm_intf = -1;
    s_cdc.data_intf = -1;
    s_cdc.ep_in = 0;
    s_cdc.ep_out = 0;

    if (locked) {
        xSemaphoreGive(s_cdc.tx_mutex);
    }

    if (was_conn && s_cdc.conn_cb) {
        s_cdc.conn_cb(false, s_cdc.cb_ctx);
    }
    ESP_LOGI(TAG, "2C53T USB CDC closed (ready for reconnect)");
}

static void open_device(uint8_t addr)
{
    if (s_cdc.dev_hdl != NULL) {
        close_device();
    }
    if (usb_host_device_open(s_cdc.client_hdl, addr, &s_cdc.dev_hdl) != ESP_OK) {
        ESP_LOGW(TAG, "Failed to open USB dev addr %u", addr);
        return;
    }

    const usb_device_desc_t *dev_desc = NULL;
    if (usb_host_get_device_descriptor(s_cdc.dev_hdl, &dev_desc) != ESP_OK || !dev_desc) {
        close_device();
        return;
    }
    ESP_LOGI(TAG, "USB device attached: VID=0x%04X PID=0x%04X",
             dev_desc->idVendor, dev_desc->idProduct);
    if (dev_desc->idVendor != USB_CDC_TARGET_VID || dev_desc->idProduct != USB_CDC_TARGET_PID) {
        ESP_LOGW(TAG, "Ignoring non-2C53T USB device");
        close_device();
        return;
    }

    const usb_config_desc_t *cfg_desc = NULL;
    if (usb_host_get_active_config_descriptor(s_cdc.dev_hdl, &cfg_desc) != ESP_OK ||
        !parse_cdc_descriptors(cfg_desc)) {
        ESP_LOGE(TAG, "Failed to parse 2C53T CDC descriptors");
        close_device();
        return;
    }

    if (s_cdc.comm_intf >= 0) {
        if (usb_host_interface_claim(s_cdc.client_hdl, s_cdc.dev_hdl,
                                     (uint8_t)s_cdc.comm_intf, 0) != ESP_OK) {
            ESP_LOGW(TAG, "Could not claim COMM intf %d (continuing)", s_cdc.comm_intf);
            s_cdc.comm_intf = -1;
        }
    }
    if (usb_host_interface_claim(s_cdc.client_hdl, s_cdc.dev_hdl,
                                 (uint8_t)s_cdc.data_intf, 0) != ESP_OK) {
        ESP_LOGE(TAG, "Failed to claim DATA intf %d", s_cdc.data_intf);
        close_device();
        return;
    }

    /* SET_LINE_CODING: 115200 8N1 (little-endian baud) */
    uint16_t ctrl_intf = (s_cdc.comm_intf >= 0) ? (uint16_t)s_cdc.comm_intf : 0u;
    const uint8_t line_coding[7] = { 0x00, 0xC2, 0x01, 0x00, 0x00, 0x00, 0x08 };
    (void)send_cdc_ctrl(0x20u, 0u, ctrl_intf, line_coding, sizeof(line_coding));

    /* SET_CONTROL_LINE_STATE: DTR=1, RTS=1 (required by 2C53T usb_debug.c spy) */
    esp_err_t dtr_err = send_cdc_ctrl(0x22u, 0x0003u, ctrl_intf, NULL, 0u);
    if (dtr_err != ESP_OK) {
        ESP_LOGW(TAG, "SET_CONTROL_LINE_STATE returned %s", esp_err_to_name(dtr_err));
    }

    /* Arm continuous Bulk IN transfer (num_bytes must be integer multiple of MPS) */
    uint16_t mps = s_cdc.ep_in_mps ? s_cdc.ep_in_mps : 64u;
    size_t rx_len = (USB_CDC_RX_BUF_SIZE / mps) * mps;
    if (rx_len == 0) rx_len = mps;

    s_cdc.in_xfer->device_handle = s_cdc.dev_hdl;
    s_cdc.in_xfer->bEndpointAddress = s_cdc.ep_in;
    s_cdc.in_xfer->num_bytes = (int)rx_len;
    s_cdc.in_xfer->callback = rx_xfer_cb;
    s_cdc.in_xfer->context = NULL;

    s_cdc.connected = true;
    s_cdc.in_inflight = true;
    if (usb_host_transfer_submit(s_cdc.in_xfer) != ESP_OK) {
        s_cdc.in_inflight = false;
        ESP_LOGE(TAG, "Failed to submit Bulk IN transfer");
        close_device();
        return;
    }

    ESP_LOGI(TAG, "2C53T USB CDC ready (IN=0x%02X/%u OUT=0x%02X/%u)",
             s_cdc.ep_in, s_cdc.ep_in_mps, s_cdc.ep_out, s_cdc.ep_out_mps);
    if (s_cdc.conn_cb) {
        s_cdc.conn_cb(true, s_cdc.cb_ctx);
    }
}

static void client_event_cb(const usb_host_client_event_msg_t *msg, void *arg)
{
    (void)arg;
    if (msg->event == USB_HOST_CLIENT_EVENT_NEW_DEV) {
        s_cdc.dev_addr = msg->new_dev.address;
        s_cdc.open_pending = true;
    } else if (msg->event == USB_HOST_CLIENT_EVENT_DEV_GONE) {
        s_cdc.gone_pending = true;
    }
}

static void usb_daemon_task(void *arg)
{
    (void)arg;
    while (true) {
        uint32_t flags = 0;
        usb_host_lib_handle_events(portMAX_DELAY, &flags);
        if (flags & USB_HOST_LIB_EVENT_FLAGS_NO_CLIENTS) {
            usb_host_device_free_all();
        }
    }
}

static void usb_client_task(void *arg)
{
    (void)arg;
    while (true) {
        usb_host_client_handle_events(s_cdc.client_hdl, pdMS_TO_TICKS(50));
        if (s_cdc.gone_pending) {
            close_device();
        }
        if (s_cdc.open_pending) {
            s_cdc.open_pending = false;
            open_device(s_cdc.dev_addr);
        }
    }
}

esp_err_t usb_cdc_host_start(usb_cdc_rx_cb_t rx_cb, usb_cdc_conn_cb_t conn_cb, void *ctx)
{
    memset(&s_cdc, 0, sizeof(s_cdc));
    s_cdc.comm_intf = -1;
    s_cdc.data_intf = -1;
    s_cdc.rx_cb = rx_cb;
    s_cdc.conn_cb = conn_cb;
    s_cdc.cb_ctx = ctx;

    s_cdc.tx_mutex  = xSemaphoreCreateMutex();
    s_cdc.tx_done   = xSemaphoreCreateBinary();
    if (!s_cdc.tx_mutex || !s_cdc.tx_done) {
        return ESP_ERR_NO_MEM;
    }

    const usb_host_config_t host_cfg = {
        .skip_phy_setup = false,
        .intr_flags = ESP_INTR_FLAG_LEVEL1,
    };
    esp_err_t err = usb_host_install(&host_cfg);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "usb_host_install failed: %s", esp_err_to_name(err));
        return err;
    }

    const usb_host_client_config_t client_cfg = {
        .is_synchronous = false,
        .max_num_event_msg = 8,
        .async = {
            .client_event_callback = client_event_cb,
            .callback_arg = NULL,
        },
    };
    err = usb_host_client_register(&client_cfg, &s_cdc.client_hdl);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "usb_host_client_register failed: %s", esp_err_to_name(err));
        return err;
    }

    if (usb_host_transfer_alloc(64, 0, &s_cdc.ctrl_xfer) != ESP_OK ||
        usb_host_transfer_alloc(USB_CDC_RX_BUF_SIZE, 0, &s_cdc.in_xfer) != ESP_OK ||
        usb_host_transfer_alloc(USB_CDC_TX_BUF_SIZE, 0, &s_cdc.out_xfer) != ESP_OK) {
        return ESP_ERR_NO_MEM;
    }

    /* Pin USB Host tasks to Core 1 so WiFi/HTTP bursts on Core 0 never stall CDC */
    xTaskCreatePinnedToCore(usb_daemon_task, "usb_daemon", 4096, NULL, 10, NULL, 1);
    xTaskCreatePinnedToCore(usb_client_task, "usb_client", 4096, NULL, 9, NULL, 1);
    ESP_LOGI(TAG, "USB-OTG Host CDC-ACM started on Core 1 (target 2E3C:5740)");
    return ESP_OK;
}

esp_err_t usb_cdc_host_write(const uint8_t *data, size_t len, uint32_t timeout_ms)
{
    if (!s_cdc.connected || !s_cdc.dev_hdl || !data || len == 0) {
        return ESP_ERR_INVALID_STATE;
    }
    if (len > USB_CDC_TX_BUF_SIZE) {
        return ESP_ERR_INVALID_SIZE;
    }
    if (xSemaphoreTake(s_cdc.tx_mutex, pdMS_TO_TICKS(timeout_ms)) != pdTRUE) {
        return ESP_ERR_TIMEOUT;
    }
    if (!s_cdc.connected || !s_cdc.dev_hdl || s_cdc.out_inflight) {
        xSemaphoreGive(s_cdc.tx_mutex);
        return ESP_ERR_INVALID_STATE;
    }

    memcpy(s_cdc.out_xfer->data_buffer, data, len);
    s_cdc.out_xfer->device_handle = s_cdc.dev_hdl;
    s_cdc.out_xfer->bEndpointAddress = s_cdc.ep_out;
    s_cdc.out_xfer->num_bytes = (int)len;
    s_cdc.out_xfer->callback = tx_xfer_cb;
    s_cdc.out_xfer->context = NULL;
    s_cdc.out_xfer->timeout_ms = timeout_ms;

    xSemaphoreTake(s_cdc.tx_done, 0);
    s_cdc.out_inflight = true;
    esp_err_t err = usb_host_transfer_submit(s_cdc.out_xfer);
    if (err != ESP_OK) {
        s_cdc.out_inflight = false;
    } else {
        if (xSemaphoreTake(s_cdc.tx_done, pdMS_TO_TICKS(timeout_ms + 150u)) != pdTRUE) {
            err = ESP_ERR_TIMEOUT;
            /* Ensure out_xfer finishes cancelling before returning if possible */
            if (s_cdc.dev_hdl && s_cdc.ep_out) {
                usb_host_endpoint_halt(s_cdc.dev_hdl, s_cdc.ep_out);
                usb_host_endpoint_flush(s_cdc.dev_hdl, s_cdc.ep_out);
                (void)xSemaphoreTake(s_cdc.tx_done, pdMS_TO_TICKS(100));
                usb_host_endpoint_clear(s_cdc.dev_hdl, s_cdc.ep_out);
            }
        } else if (s_cdc.last_tx_status != USB_TRANSFER_STATUS_COMPLETED) {
            err = ESP_FAIL;
        }
    }
    xSemaphoreGive(s_cdc.tx_mutex);
    return err;
}

bool usb_cdc_host_is_connected(void)
{
    return s_cdc.connected;
}

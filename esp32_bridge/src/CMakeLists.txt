idf_component_register(
    SRCS
        "main.c"
        "esp_comm_host.c"
        "bridge_sync.c"
        "usb_cdc_host.c"
        "scope_poller.c"
        "wifi_mgr.c"
        "captive_dns.c"
        "mdns_responder.c"
        "web_server.c"
    INCLUDE_DIRS "."
)

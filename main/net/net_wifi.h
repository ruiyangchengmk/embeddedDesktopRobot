#ifndef NET_WIFI_H
#define NET_WIFI_H

#include <stdint.h>
#include "hal/hal_common.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    const char *ssid;
    const char *password;
    uint8_t max_retries;
} net_wifi_config_t;

/**
 * @brief Initialize WiFi in Station mode.
 *
 * The strings are copied by ESP-IDF. Do not commit production credentials;
 * load them from provisioning/NVS in the application layer.
 *
 * @param config Runtime Wi-Fi credentials and retry limit.
 * @return HAL_OK on success.
 */
hal_err_t net_wifi_init(const net_wifi_config_t *config);

/**
 * @brief Stop Wi-Fi and release module-owned handlers/resources.
 */
hal_err_t net_wifi_deinit(void);

/**
 * @brief Block until WiFi is connected and IP is obtained.
 *
 * @param timeout_ms Max wait time in milliseconds.
 * @return HAL_OK if connected within timeout.
 */
hal_err_t net_wifi_wait_connected(uint32_t timeout_ms);

#ifdef __cplusplus
}
#endif

#endif /* NET_WIFI_H */

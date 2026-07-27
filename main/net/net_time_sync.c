#include "net_time_sync.h"

#include "esp_log.h"
#include "esp_netif_sntp.h"
#include "freertos/FreeRTOS.h"

static const char *TAG = "NET_TIME";

hal_err_t net_time_sync(const char *server, uint32_t timeout_ms)
{
    const char *ntp_server = (server && server[0]) ? server : "pool.ntp.org";
    if (timeout_ms == 0) {
        return HAL_ERR_INVALID_ARG;
    }

    esp_sntp_config_t config = ESP_NETIF_SNTP_DEFAULT_CONFIG(ntp_server);
    esp_err_t err = esp_netif_sntp_init(&config);
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SNTP init failed: %s", esp_err_to_name(err));
        return HAL_ERR;
    }

    err = esp_netif_sntp_sync_wait(pdMS_TO_TICKS(timeout_ms));
    esp_netif_sntp_deinit();
    if (err != ESP_OK) {
        ESP_LOGE(TAG, "SNTP sync failed: %s", esp_err_to_name(err));
        return err == ESP_ERR_TIMEOUT ? HAL_ERR_TIMEOUT : HAL_ERR;
    }

    ESP_LOGI(TAG, "System time synchronized via %s", ntp_server);
    return HAL_OK;
}

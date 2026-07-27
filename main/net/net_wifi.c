#include "net_wifi.h"
#include <string.h>
#include "esp_wifi.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_log.h"
#include "nvs_flash.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "freertos/event_groups.h"

#define WIFI_CONNECTED_BIT  BIT0
#define WIFI_FAIL_BIT       BIT1

static const char *TAG = "NET_WIFI";
static EventGroupHandle_t s_wifi_event_group = NULL;
static int s_retry_num = 0;
static int s_max_retries = 10;
static bool s_initialized = false;
static esp_event_handler_instance_t s_instance_any_id;
static esp_event_handler_instance_t s_instance_got_ip;
static esp_netif_t *s_sta_netif = NULL;

static void wifi_event_handler(void *arg, esp_event_base_t event_base,
                               int32_t event_id, void *event_data)
{
    if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_START) {
        esp_wifi_connect();
    } else if (event_base == WIFI_EVENT && event_id == WIFI_EVENT_STA_DISCONNECTED) {
        if (s_retry_num < s_max_retries) {
            esp_wifi_connect();
            s_retry_num++;
            ESP_LOGI(TAG, "retry to connect to the AP");
        } else {
            xEventGroupSetBits(s_wifi_event_group, WIFI_FAIL_BIT);
        }
        ESP_LOGI(TAG, "connect to the AP fail");
    } else if (event_base == IP_EVENT && event_id == IP_EVENT_STA_GOT_IP) {
        ip_event_got_ip_t *event = (ip_event_got_ip_t *)event_data;
        ESP_LOGI(TAG, "got ip:" IPSTR, IP2STR(&event->ip_info.ip));
        s_retry_num = 0;
        xEventGroupSetBits(s_wifi_event_group, WIFI_CONNECTED_BIT);
    }
}

hal_err_t net_wifi_init(const net_wifi_config_t *config)
{
    if (s_initialized) {
        return HAL_OK;
    }
    if (!config || !config->ssid || !config->password) {
        return HAL_ERR_INVALID_ARG;
    }
    size_t ssid_len = strnlen(config->ssid, 33);
    size_t password_len = strnlen(config->password, 65);
    if (ssid_len == 0 || ssid_len > 32 || password_len > 64) {
        return HAL_ERR_INVALID_ARG;
    }
    s_max_retries = config->max_retries ? config->max_retries : 10;
    s_retry_num = 0;

    s_wifi_event_group = xEventGroupCreate();
    if (!s_wifi_event_group) {
        ESP_LOGE(TAG, "Failed to create WiFi event group");
        return HAL_ERR_NO_MEM;
    }

    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        if (nvs_flash_erase() != ESP_OK) {
            goto fail;
        }
        err = nvs_flash_init();
    }
    if (err != ESP_OK) {
        goto fail;
    }

    err = esp_netif_init();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "esp_netif_init failed: %s", esp_err_to_name(err));
        goto fail;
    }

    err = esp_event_loop_create_default();
    if (err != ESP_OK && err != ESP_ERR_INVALID_STATE) {
        ESP_LOGE(TAG, "esp_event_loop_create_default failed: %s", esp_err_to_name(err));
        goto fail;
    }

    s_sta_netif = esp_netif_create_default_wifi_sta();
    if (!s_sta_netif) {
        goto fail;
    }

    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    if (esp_wifi_init(&cfg) != ESP_OK) {
        goto fail;
    }

    if (esp_event_handler_instance_register(
            WIFI_EVENT, ESP_EVENT_ANY_ID, &wifi_event_handler, NULL,
            &s_instance_any_id) != ESP_OK) {
        goto fail_wifi;
    }
    if (esp_event_handler_instance_register(
            IP_EVENT, IP_EVENT_STA_GOT_IP, &wifi_event_handler, NULL,
            &s_instance_got_ip) != ESP_OK) {
        esp_event_handler_instance_unregister(
            WIFI_EVENT, ESP_EVENT_ANY_ID, s_instance_any_id);
        goto fail_wifi;
    }

    wifi_config_t wifi_config = {0};
    memcpy(wifi_config.sta.ssid, config->ssid, ssid_len);
    memcpy(wifi_config.sta.password, config->password, password_len);
    wifi_config.sta.threshold.authmode =
        password_len == 0 ? WIFI_AUTH_OPEN : WIFI_AUTH_WPA2_PSK;
    if (esp_wifi_set_mode(WIFI_MODE_STA) != ESP_OK ||
        esp_wifi_set_config(WIFI_IF_STA, &wifi_config) != ESP_OK ||
        esp_wifi_start() != ESP_OK) {
        esp_event_handler_instance_unregister(
            IP_EVENT, IP_EVENT_STA_GOT_IP, s_instance_got_ip);
        esp_event_handler_instance_unregister(
            WIFI_EVENT, ESP_EVENT_ANY_ID, s_instance_any_id);
        goto fail_wifi;
    }

    s_initialized = true;
    ESP_LOGI(TAG, "wifi_init_sta finished.");
    return HAL_OK;

fail_wifi:
    (void)esp_wifi_stop();
    if (s_sta_netif) {
        esp_netif_destroy_default_wifi(s_sta_netif);
        s_sta_netif = NULL;
    }
    esp_wifi_deinit();
fail:
    if (s_sta_netif) {
        esp_netif_destroy_default_wifi(s_sta_netif);
        s_sta_netif = NULL;
    }
    if (s_wifi_event_group) {
        vEventGroupDelete(s_wifi_event_group);
        s_wifi_event_group = NULL;
    }
    return HAL_ERR;
}

hal_err_t net_wifi_wait_connected(uint32_t timeout_ms)
{
    if (!s_wifi_event_group) {
        return HAL_ERR_NOT_INIT;
    }

    EventBits_t bits = xEventGroupWaitBits(s_wifi_event_group,
            WIFI_CONNECTED_BIT | WIFI_FAIL_BIT,
            pdFALSE,
            pdFALSE,
            pdMS_TO_TICKS(timeout_ms));

    if (bits & WIFI_CONNECTED_BIT) {
        return HAL_OK;
    } else if (bits & WIFI_FAIL_BIT) {
        return HAL_ERR;
    }
    return HAL_ERR_TIMEOUT;
}

hal_err_t net_wifi_deinit(void)
{
    if (!s_initialized) {
        return HAL_OK;
    }
    s_initialized = false;
    (void)esp_wifi_stop();
    esp_event_handler_instance_unregister(
        IP_EVENT, IP_EVENT_STA_GOT_IP, s_instance_got_ip);
    esp_event_handler_instance_unregister(
        WIFI_EVENT, ESP_EVENT_ANY_ID, s_instance_any_id);
    if (s_sta_netif) {
        esp_netif_destroy_default_wifi(s_sta_netif);
        s_sta_netif = NULL;
    }
    (void)esp_wifi_deinit();
    if (s_wifi_event_group) {
        vEventGroupDelete(s_wifi_event_group);
        s_wifi_event_group = NULL;
    }
    s_retry_num = 0;
    return HAL_OK;
}

#include "minimax_gateway_client.h"

#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "cJSON.h"
#include "esp_crt_bundle.h"
#include "esp_http_client.h"
#include "esp_log.h"
#include "esp_random.h"
#include "mbedtls/md.h"

static const char *TAG = "MINIMAX_GATEWAY";

extern const unsigned char minimax_gateway_ca_pem_start[]
    asm("_binary_certs_minimax_gateway_ca_pem_start");

typedef struct {
    char *buffer;
    size_t capacity;
    size_t length;
    bool overflowed;
} http_response_buffer_t;

static esp_err_t http_event_handler(esp_http_client_event_t *event)
{
    http_response_buffer_t *response = event->user_data;
    if (event->event_id != HTTP_EVENT_ON_DATA || !response || event->data_len <= 0) {
        return ESP_OK;
    }

    size_t available = response->capacity - response->length - 1;
    size_t incoming = (size_t)event->data_len;
    if (incoming > available) {
        response->overflowed = true;
        incoming = available;
    }
    if (incoming > 0) {
        memcpy(response->buffer + response->length, event->data, incoming);
        response->length += incoming;
        response->buffer[response->length] = '\0';
    }
    return ESP_OK;
}

bool minimax_gateway_time_is_valid(void)
{
    return time(NULL) >= 1704067200;  // 2024-01-01 UTC
}

const char *minimax_gateway_embedded_ca_pem(void)
{
    return (const char *)minimax_gateway_ca_pem_start;
}

static void make_nonce(char out[33])
{
    for (size_t i = 0; i < 16; ++i) {
        unsigned value = esp_random() & 0xffU;
        snprintf(out + (i * 2), 3, "%02x", value);
    }
    out[32] = '\0';
}

static bool hmac_sha256_hex(const char *secret, const char *message, char out[65])
{
    unsigned char digest[32];
    const mbedtls_md_info_t *info = mbedtls_md_info_from_type(MBEDTLS_MD_SHA256);
    if (!info ||
        mbedtls_md_hmac(info,
                        (const unsigned char *)secret, strlen(secret),
                        (const unsigned char *)message, strlen(message),
                        digest) != 0) {
        return false;
    }

    for (size_t i = 0; i < sizeof(digest); ++i) {
        snprintf(out + (i * 2), 3, "%02x", digest[i]);
    }
    out[64] = '\0';
    return true;
}

static char *build_request_json(const minimax_gateway_request_t *request)
{
    cJSON *root = cJSON_CreateObject();
    if (!root) {
        return NULL;
    }

    cJSON_AddStringToObject(root, "mode", request->mode);
    cJSON_AddStringToObject(root, "text", request->text);
    if (request->include_sensor_context) {
        cJSON *context = cJSON_AddObjectToObject(root, "context");
        if (!context) {
            cJSON_Delete(root);
            return NULL;
        }
        cJSON_AddNumberToObject(context, "angle", request->angle);
        cJSON_AddNumberToObject(context, "distance_cm", request->distance_cm);
    }

    char *json = cJSON_PrintUnformatted(root);
    cJSON_Delete(root);
    return json;
}

static hal_err_t parse_gateway_response(const char *json,
                                        minimax_gateway_response_t *response)
{
    cJSON *root = cJSON_Parse(json);
    if (!root) {
        return HAL_ERR;
    }

    const cJSON *request_id = cJSON_GetObjectItemCaseSensitive(root, "request_id");
    const cJSON *speech = cJSON_GetObjectItemCaseSensitive(root, "speech");
    const cJSON *expression = cJSON_GetObjectItemCaseSensitive(root, "expression");
    if (!cJSON_IsString(request_id) || !cJSON_IsString(speech) ||
        !cJSON_IsString(expression)) {
        cJSON_Delete(root);
        return HAL_ERR;
    }
    if (strnlen(request_id->valuestring, sizeof(response->request_id)) >=
            sizeof(response->request_id) ||
        strnlen(speech->valuestring, sizeof(response->speech)) >=
            sizeof(response->speech) ||
        (strcmp(expression->valuestring, "neutral") != 0 &&
         strcmp(expression->valuestring, "happy") != 0 &&
         strcmp(expression->valuestring, "warning") != 0 &&
         strcmp(expression->valuestring, "thinking") != 0)) {
        cJSON_Delete(root);
        return HAL_ERR;
    }

    snprintf(response->request_id, sizeof(response->request_id), "%s",
             request_id->valuestring);
    snprintf(response->speech, sizeof(response->speech), "%s", speech->valuestring);
    snprintf(response->expression, sizeof(response->expression), "%s",
             expression->valuestring);
    cJSON_Delete(root);
    return HAL_OK;
}

hal_err_t minimax_gateway_chat(const minimax_gateway_config_t *config,
                               const minimax_gateway_request_t *request,
                               minimax_gateway_response_t *response)
{
    if (!config || !request || !response || !config->endpoint_url ||
        !config->device_id || !config->device_secret || !request->mode ||
        !request->text || config->endpoint_url[0] == '\0' ||
        config->device_id[0] == '\0' || config->device_secret[0] == '\0') {
        return HAL_ERR_INVALID_ARG;
    }
    if (strncmp(config->endpoint_url, "https://", 8) != 0 ||
        strlen(config->device_id) > 64 || strlen(config->device_secret) < 32) {
        return HAL_ERR_INVALID_ARG;
    }
    if (strcmp(request->mode, "assistant") != 0 &&
        strcmp(request->mode, "status_explain") != 0 &&
        strcmp(request->mode, "expression") != 0) {
        return HAL_ERR_INVALID_ARG;
    }
    if (request->include_sensor_context &&
        (request->angle < 0 || request->angle > 180 ||
         !isfinite(request->distance_cm) ||
         request->distance_cm < 0.0f || request->distance_cm > 500.0f)) {
        return HAL_ERR_INVALID_ARG;
    }
    size_t text_len = strnlen(request->text, MINIMAX_GATEWAY_MAX_TEXT + 1);
    if (text_len == 0 || text_len > MINIMAX_GATEWAY_MAX_TEXT) {
        return HAL_ERR_INVALID_ARG;
    }
    if (!minimax_gateway_time_is_valid()) {
        ESP_LOGE(TAG, "System time is not synchronized");
        return HAL_ERR_NOT_INIT;
    }

    char *body = build_request_json(request);
    if (!body) {
        return HAL_ERR_NO_MEM;
    }

    char nonce[33];
    char timestamp[24];
    char signature[65];
    make_nonce(nonce);
    snprintf(timestamp, sizeof(timestamp), "%lld", (long long)time(NULL));

    size_t canonical_len = strlen(timestamp) + strlen(nonce) + strlen(body) + 3;
    char *canonical = malloc(canonical_len);
    if (!canonical) {
        cJSON_free(body);
        return HAL_ERR_NO_MEM;
    }
    snprintf(canonical, canonical_len, "%s\n%s\n%s", timestamp, nonce, body);
    bool signed_ok = hmac_sha256_hex(config->device_secret, canonical, signature);
    free(canonical);
    if (!signed_ok) {
        cJSON_free(body);
        return HAL_ERR;
    }

    char response_json[1024] = {0};
    http_response_buffer_t response_buffer = {
        .buffer = response_json,
        .capacity = sizeof(response_json),
    };
    esp_http_client_config_t http_config = {
        .url = config->endpoint_url,
        .method = HTTP_METHOD_POST,
        .timeout_ms = config->timeout_ms > 0 ? config->timeout_ms : 15000,
        .cert_pem = config->server_ca_pem,
        .crt_bundle_attach =
            config->server_ca_pem ? NULL : esp_crt_bundle_attach,
        .event_handler = http_event_handler,
        .user_data = &response_buffer,
    };
    esp_http_client_handle_t client = esp_http_client_init(&http_config);
    if (!client) {
        cJSON_free(body);
        return HAL_ERR_NO_MEM;
    }

    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_header(client, "X-Device-ID", config->device_id);
    esp_http_client_set_header(client, "X-Timestamp", timestamp);
    esp_http_client_set_header(client, "X-Nonce", nonce);
    esp_http_client_set_header(client, "X-Signature", signature);
    esp_http_client_set_post_field(client, body, (int)strlen(body));

    esp_err_t err = esp_http_client_perform(client);
    int status = esp_http_client_get_status_code(client);
    esp_http_client_cleanup(client);
    cJSON_free(body);

    if (err != ESP_OK) {
        ESP_LOGE(TAG, "Gateway request failed: %s", esp_err_to_name(err));
        return err == ESP_ERR_TIMEOUT ? HAL_ERR_TIMEOUT : HAL_ERR;
    }
    if (response_buffer.overflowed || status != 200) {
        ESP_LOGE(TAG, "Gateway response rejected: status=%d overflow=%d",
                 status, response_buffer.overflowed);
        return HAL_ERR;
    }

    memset(response, 0, sizeof(*response));
    return parse_gateway_response(response_json, response);
}

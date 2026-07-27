#ifndef MINIMAX_GATEWAY_CLIENT_H
#define MINIMAX_GATEWAY_CLIENT_H

#include <stdbool.h>
#include <stddef.h>

#include "hal/hal_common.h"

#ifdef __cplusplus
extern "C" {
#endif

#define MINIMAX_GATEWAY_MAX_TEXT       512
#define MINIMAX_GATEWAY_MAX_SPEECH     256
#define MINIMAX_GATEWAY_MAX_EXPRESSION 24

typedef struct {
    const char *endpoint_url;
    const char *device_id;
    const char *device_secret;
    /**
     * Optional PEM CA certificate for a private/self-managed HTTPS endpoint.
     * Leave NULL to use ESP-IDF's public CA bundle.
     */
    const char *server_ca_pem;
    int timeout_ms;
} minimax_gateway_config_t;

typedef struct {
    const char *mode;
    const char *text;
    bool include_sensor_context;
    int angle;
    float distance_cm;
} minimax_gateway_request_t;

typedef struct {
    char request_id[40];
    char speech[MINIMAX_GATEWAY_MAX_SPEECH];
    char expression[MINIMAX_GATEWAY_MAX_EXPRESSION];
} minimax_gateway_response_t;

/**
 * Calls the Tencent Cloud gateway over HTTPS.
 *
 * Requirements:
 * - Wi-Fi is connected.
 * - System time has been synchronized (for example with SNTP).
 * - endpoint_url uses HTTPS.
 * - server_ca_pem is set when the endpoint certificate is not publicly trusted.
 * - device_secret is provisioned per device and is not committed to Git.
 */
hal_err_t minimax_gateway_chat(const minimax_gateway_config_t *config,
                               const minimax_gateway_request_t *request,
                               minimax_gateway_response_t *response);

bool minimax_gateway_time_is_valid(void);

/**
 * Returns the project-embedded CA for the deployed no-domain Tencent Cloud
 * endpoint. Assign this to minimax_gateway_config_t.server_ca_pem.
 */
const char *minimax_gateway_embedded_ca_pem(void);

#ifdef __cplusplus
}
#endif

#endif

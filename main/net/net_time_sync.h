#ifndef NET_TIME_SYNC_H
#define NET_TIME_SYNC_H

#include <stdint.h>
#include "hal/hal_common.h"

#ifdef __cplusplus
extern "C" {
#endif

/**
 * Synchronize system wall-clock time with SNTP.
 *
 * Call after Wi-Fi has obtained an IP address. The temporary SNTP service is
 * deinitialized after success/timeout; the synchronized system clock keeps
 * running and can then be used for gateway request timestamps.
 *
 * @param server NTP host name, or NULL/empty for pool.ntp.org.
 * @param timeout_ms Maximum wait time.
 */
hal_err_t net_time_sync(const char *server, uint32_t timeout_ms);

#ifdef __cplusplus
}
#endif

#endif

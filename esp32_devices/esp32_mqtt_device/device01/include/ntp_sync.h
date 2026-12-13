#ifndef NTP_SYNC_H
#define NTP_SYNC_H

#include <stdbool.h>
#include <stdint.h>

/**
 * @brief Starts the non-blocking NTP synchronization task pinned to Core 0.
 *        Initiates SNTP once WiFi is connected and tracks valid system time.
 * @return true if task creation succeeded, false otherwise.
 */
bool ntpSyncStartTask(void);

/**
 * @brief Thread-safe check returning true once system epoch >= NTP_MIN_VALID_EPOCH.
 */
bool ntpSyncIsSynced(void);

#endif  // NTP_SYNC_H

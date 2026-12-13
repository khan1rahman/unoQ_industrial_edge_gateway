#ifndef WIFI_MANAGER_H
#define WIFI_MANAGER_H

#include <stdbool.h>
#include <stdint.h>

/**
 * @brief Starts the non-blocking WiFi manager task pinned to Core 0.
 * @return true if task creation succeeded, false otherwise.
 */
bool wifiManagerStartTask(void);

/**
 * @brief Returns true if WiFi is currently connected (WL_CONNECTED).
 */
bool wifiManagerIsConnected(void);

/**
 * @brief Returns true only after WiFi has remained connected for at least
 *        MQTT_WAIT_AFTER_WIFI_MS (10 seconds) using rollover-safe millis() math.
 * @param now_ms Current millis() timestamp.
 */
bool wifiManagerIsReadyForMqtt(uint32_t now_ms);

/**
 * @brief Pure timing helper checking whether elapsed connection time meets wait_ms.
 */
bool wifiTimingIsWaitElapsed(bool is_connected,
                             uint32_t connected_since_ms,
                             uint32_t now_ms,
                             uint32_t wait_ms);

#endif  // WIFI_MANAGER_H

#ifndef MQTT_HANDLER_H
#define MQTT_HANDLER_H

#include <stdbool.h>

#include "esp_structs.h"

/**
 * @brief Initializes TLS MQTT client, identity, provisioning state, mutex,
 *        and launches Core 0 subscribe/connect and publish tasks.
 */
bool mqttHandlerStartTasks(AppQueues* queues,
                           const DeviceIdentity* identity,
                           const ProvisionedConfig* initial_cfg,
                           DeviceMode initial_mode);

/**
 * @brief Thread-safe check of current MQTT broker connection state.
 */
bool mqttHandlerIsConnected(void);

/**
 * @brief Returns true only when connected in OPERATIONAL mode.
 */
bool mqttHandlerIsOperationalConnected(void);

/**
 * @brief Returns current lifecycle mode (PROVISIONING, OPERATIONAL, DENIED_BACKOFF).
 */
DeviceMode mqttHandlerGetMode(void);

/**
 * @brief Copies the hardware-derived DeviceIdentity into out_id.
 */
bool mqttHandlerGetIdentity(DeviceIdentity* out_id);

/**
 * @brief Copies the active ProvisionedConfig into out_cfg.
 */
bool mqttHandlerGetConfig(ProvisionedConfig* out_cfg);

/**
 * @brief Applies newly persisted NVS provisioning config, clears stale queue
 *        items, and requests reconnect into OPERATIONAL mode.
 */
void mqttHandlerApplyProvisioning(const ProvisionedConfig* new_cfg);

/**
 * @brief Transitions the device into DENIED_BACKOFF mode and disconnects MQTT.
 */
void mqttHandlerEnterDeniedBackoff(void);

#endif  // MQTT_HANDLER_H

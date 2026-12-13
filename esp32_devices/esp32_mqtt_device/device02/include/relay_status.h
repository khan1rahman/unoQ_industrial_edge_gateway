#ifndef RELAY_STATUS_H
#define RELAY_STATUS_H

#include <stdbool.h>

#include "esp_structs.h"

/**
 * @brief Starts the relay_status_task pinned to Core 1.
 *        Publishes periodic heartbeats, periodic relay_status syncs, and
 *        immediate relay_status updates when notified by relay_trigger_task.
 */
bool relayStatusStartTask(AppQueues* queues);

/**
 * @brief Notifies relay_status_task to immediately forward the current
 *        relay_status to MQTT (called after relay_trigger_task processes a command).
 */
void relayStatusNotifyPublish(void);

#endif  // RELAY_STATUS_H

#ifndef RX_HANDLER_TASK_H
#define RX_HANDLER_TASK_H

#include <stdbool.h>

#include "esp_structs.h"

/**
 * @brief Starts the MQTT received-data consumer task pinned to Core 1.
 *        Handles factory reset inputs, onboarding responses, and downlink
 *        relay commands (forwarding valid commands to relay_trigger_queue).
 */
bool rxHandlerStartTask(AppQueues* queues);

#endif  // RX_HANDLER_TASK_H

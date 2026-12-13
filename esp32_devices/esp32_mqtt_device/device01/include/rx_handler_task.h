#ifndef RX_HANDLER_TASK_H
#define RX_HANDLER_TASK_H

#include "esp_structs.h"

/**
 * @brief Starts the MQTT received-data consumer task pinned to Core 1.
 * @param queues Pointer to initialized AppQueues (uses mqtt_received_data_queue).
 * @return true if task creation succeeded, false otherwise.
 */
bool rxHandlerStartTask(AppQueues* queues);

#endif  // RX_HANDLER_TASK_H

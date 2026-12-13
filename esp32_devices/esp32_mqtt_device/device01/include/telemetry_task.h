#ifndef TELEMETRY_TASK_H
#define TELEMETRY_TASK_H

#include "esp_structs.h"

/**
 * @brief Starts the Stage 1 telemetry producer task pinned to Core 1.
 * @param queues Pointer to initialized AppQueues (uses mqtt_publish_queue).
 * @return true if task creation succeeded, false otherwise.
 */
bool telemetryStartTask(AppQueues* queues);

#endif  // TELEMETRY_TASK_H

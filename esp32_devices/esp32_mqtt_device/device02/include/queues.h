#ifndef QUEUES_H
#define QUEUES_H

#include "esp_structs.h"

/**
 * @brief Creates inter-task FreeRTOS queues inside the provided AppQueues struct.
 * @param queues Pointer to AppQueues container to initialize.
 * @return true if all queues were created successfully, false otherwise.
 */
bool queuesInit(AppQueues* queues);

#endif  // QUEUES_H

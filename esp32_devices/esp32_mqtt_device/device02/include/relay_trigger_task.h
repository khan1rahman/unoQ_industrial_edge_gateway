#ifndef RELAY_TRIGGER_TASK_H
#define RELAY_TRIGGER_TASK_H

#include <stdbool.h>
#include <stdint.h>

#include "esp_structs.h"
#include "pinouts.h"

/**
 * @brief Initializes all 4 relay GPIOs to safe OFF state ([0, 0, 0, 0])
 *        according to RELAY_OFF_LEVEL before WiFi/MQTT startup.
 */
void relayHardwareInit(void);

/**
 * @brief Thread-safe getter copying current 4-channel relay states (0 or 1).
 */
void relayStatusGetSnapshot(uint8_t out_states[NUM_RELAY_CHANNELS]);

/**
 * @brief Starts the relay_trigger_task pinned to Core 1.
 *        Consumes RelayCommand items from relay_trigger_queue, compares against
 *        current relay status, and drives only changed relay GPIOs.
 */
bool relayTriggerStartTask(AppQueues* queues);

#endif  // RELAY_TRIGGER_TASK_H

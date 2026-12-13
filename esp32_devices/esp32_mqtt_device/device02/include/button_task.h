#ifndef BUTTON_TASK_H
#define BUTTON_TASK_H

#include <stdbool.h>

#include "esp_structs.h"

/**
 * @brief Initializes pushbutton GPIOs as INPUT_PULLUP.
 */
void buttonHardwareInit(void);

/**
 * @brief Starts the pushbutton debounce/input task pinned to Core 1.
 *        Sends toggle commands to relay_trigger_queue on debounced press.
 */
bool buttonStartTask(AppQueues* queues);

#endif  // BUTTON_TASK_H

#include "button_task.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>

#include "pinouts.h"

static constexpr uint32_t BUTTON_TASK_STACK_SIZE = 3072U;
static constexpr UBaseType_t BUTTON_TASK_PRIORITY = 1U;
static constexpr BaseType_t BUTTON_TASK_CORE = 1;
static constexpr uint32_t BUTTON_DEBOUNCE_MS = 50UL;
static constexpr uint32_t BUTTON_POLL_INTERVAL_MS = 10UL;

void buttonHardwareInit(void) {
    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        pinMode(BUTTON_PINS[i], INPUT_PULLUP);
    }
}

static void buttonTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    if (queues == nullptr || queues->relay_trigger_queue == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    int last_raw[NUM_RELAY_CHANNELS];
    int stable_state[NUM_RELAY_CHANNELS];
    uint32_t last_change_ms[NUM_RELAY_CHANNELS];
    const uint32_t init_ms = millis();

    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        const int reading = digitalRead(BUTTON_PINS[i]);
        last_raw[i] = reading;
        stable_state[i] = reading;
        last_change_ms[i] = init_ms;
    }

    Serial.printf("[BUTTON] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        const uint32_t now_ms = millis();

        for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
            const int reading = digitalRead(BUTTON_PINS[i]);
            if (reading != last_raw[i]) {
                last_raw[i] = reading;
                last_change_ms[i] = now_ms;
            }

            if (static_cast<uint32_t>(now_ms - last_change_ms[i]) >= BUTTON_DEBOUNCE_MS &&
                reading != stable_state[i]) {
                stable_state[i] = reading;

                if (stable_state[i] == LOW) {
                    RelayCommand cmd;
                    memset(&cmd, 0, sizeof(cmd));
                    cmd.is_toggle = true;
                    cmd.channel = i;
                    cmd.force_publish = false;

                    if (xQueueSend(queues->relay_trigger_queue, &cmd, 0) == pdPASS) {
                        Serial.printf("[BUTTON] Button %u (GPIO %u) pressed -> toggle relay %u\n",
                                      static_cast<unsigned int>(i + 1U),
                                      static_cast<unsigned int>(BUTTON_PINS[i]),
                                      static_cast<unsigned int>(i + 1U));
                    } else {
                        Serial.println("[BUTTON] Warning: relay_trigger_queue full");
                    }
                }
            }
        }

        vTaskDelay(pdMS_TO_TICKS(BUTTON_POLL_INTERVAL_MS));
    }
}

bool buttonStartTask(AppQueues* queues) {
    if (queues == nullptr || queues->relay_trigger_queue == nullptr) {
        return false;
    }

    const BaseType_t created = xTaskCreatePinnedToCore(
        buttonTask,
        "button_task",
        BUTTON_TASK_STACK_SIZE,
        queues,
        BUTTON_TASK_PRIORITY,
        nullptr,
        BUTTON_TASK_CORE);

    return created == pdPASS;
}

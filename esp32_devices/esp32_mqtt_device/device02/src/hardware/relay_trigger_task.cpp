#include "relay_trigger_task.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>

#include "relay_status.h"

static constexpr uint32_t RELAY_TASK_STACK_SIZE = 4096U;
static constexpr UBaseType_t RELAY_TASK_PRIORITY = 2U;
static constexpr BaseType_t RELAY_TASK_CORE = 1;

static portMUX_TYPE s_relay_mux = portMUX_INITIALIZER_UNLOCKED;
static uint8_t s_relay_states[NUM_RELAY_CHANNELS] = {0U, 0U, 0U, 0U};

void relayHardwareInit(void) {
    portENTER_CRITICAL(&s_relay_mux);
    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        pinMode(RELAY_PINS[i], OUTPUT);
        digitalWrite(RELAY_PINS[i], RELAY_OFF_LEVEL);
        s_relay_states[i] = 0U;
    }
    portEXIT_CRITICAL(&s_relay_mux);
}

void relayStatusGetSnapshot(uint8_t out_states[NUM_RELAY_CHANNELS]) {
    if (out_states == nullptr) {
        return;
    }
    portENTER_CRITICAL(&s_relay_mux);
    memcpy(out_states, s_relay_states, NUM_RELAY_CHANNELS);
    portEXIT_CRITICAL(&s_relay_mux);
}

static void relayTriggerTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    if (queues == nullptr || queues->relay_trigger_queue == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    RelayCommand cmd;
    Serial.printf("[RELAY] Running on Core %d (trigger=%s)\n",
                  xPortGetCoreID(),
                  (RELAY_ON_LEVEL == LOW) ? "ACTIVE_LOW" : "ACTIVE_HIGH");

    for (;;) {
        if (xQueueReceive(queues->relay_trigger_queue, &cmd, portMAX_DELAY) == pdTRUE) {
            uint8_t current[NUM_RELAY_CHANNELS] = {0U, 0U, 0U, 0U};
            uint8_t target[NUM_RELAY_CHANNELS] = {0U, 0U, 0U, 0U};
            bool any_changed = false;

            relayStatusGetSnapshot(current);

            if (cmd.is_toggle) {
                memcpy(target, current, NUM_RELAY_CHANNELS);
                if (cmd.channel < NUM_RELAY_CHANNELS) {
                    target[cmd.channel] = (current[cmd.channel] == 0U) ? 1U : 0U;
                }
            } else {
                for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
                    if (cmd.relays[i] < 0) {
                        target[i] = current[i];
                    } else {
                        target[i] = (cmd.relays[i] != 0) ? 1U : 0U;
                    }
                }
            }

            // Compare desired command against current status; only drive changed relays
            for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
                if (target[i] == current[i]) {
                    continue;
                }

                digitalWrite(RELAY_PINS[i], (target[i] != 0U) ? RELAY_ON_LEVEL : RELAY_OFF_LEVEL);

                portENTER_CRITICAL(&s_relay_mux);
                s_relay_states[i] = target[i];
                portEXIT_CRITICAL(&s_relay_mux);

                any_changed = true;
                Serial.printf("[RELAY] Channel %u (GPIO %u) -> %s\n",
                              static_cast<unsigned int>(i + 1U),
                              static_cast<unsigned int>(RELAY_PINS[i]),
                              (target[i] != 0U) ? "ON" : "OFF");
            }

            if (!any_changed) {
                Serial.println("[RELAY] Command matches current status; no GPIO retrigger");
            }

            if (any_changed || cmd.force_publish) {
                relayStatusNotifyPublish();
            }
        }
    }
}

bool relayTriggerStartTask(AppQueues* queues) {
    if (queues == nullptr || queues->relay_trigger_queue == nullptr) {
        return false;
    }

    const BaseType_t created = xTaskCreatePinnedToCore(
        relayTriggerTask,
        "relay_trigger_task",
        RELAY_TASK_STACK_SIZE,
        queues,
        RELAY_TASK_PRIORITY,
        nullptr,
        RELAY_TASK_CORE);

    return created == pdPASS;
}

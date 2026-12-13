#include "rx_handler_task.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>

#include "credentials.h"
#include "mqtt_handler.h"
#include "nvs_config.h"
#include "payload.h"
#include "pinouts.h"

static constexpr uint32_t RX_TASK_STACK_SIZE = 6144U;
static constexpr UBaseType_t RX_TASK_PRIORITY = 1U;
static constexpr BaseType_t RX_TASK_CORE = 1;
static constexpr size_t SERIAL_CMD_BUF_LEN = 32U;

static void handleFactoryResetInputs(uint32_t now_ms,
                                     bool* btn_pressing,
                                     uint32_t* btn_press_start_ms,
                                     char* serial_buf,
                                     size_t* serial_idx) {
    if (digitalRead(PIN_FACTORY_RESET_BTN) == LOW) {
        if (!(*btn_pressing)) {
            *btn_pressing = true;
            *btn_press_start_ms = now_ms;
        } else if (static_cast<uint32_t>(now_ms - *btn_press_start_ms) >= FACTORY_RESET_HOLD_MS) {
            Serial.println("[RESET] BOOT button held 3s; clearing NVS 'unoq_cfg' and restarting...");
            nvsConfigClear();
            ESP.restart();
        }
    } else {
        *btn_pressing = false;
    }

    while (Serial.available() > 0) {
        const char ch = static_cast<char>(Serial.read());
        if (ch == '\r' || ch == '\n') {
            serial_buf[*serial_idx] = '\0';
            if (strcmp(serial_buf, "FACTORY_RESET") == 0) {
                Serial.println("[RESET] Serial FACTORY_RESET received; clearing NVS 'unoq_cfg' and restarting...");
                nvsConfigClear();
                ESP.restart();
            }
            *serial_idx = 0U;
        } else if (*serial_idx < (SERIAL_CMD_BUF_LEN - 1U)) {
            serial_buf[(*serial_idx)++] = ch;
        }
    }
}

static void handleOnboardingMessage(const DeviceIdentity* id,
                                    const MqttReceivedMessage* rx_msg) {
    bool is_for_me = false;
    bool authenticated = false;
    bool denied = false;
    char reason[64] = {0};
    ProvisionedConfig new_cfg;

    if (!payloadParseOnboardingResponse(
            rx_msg->payload,
            id->device_id,
            &is_for_me,
            &authenticated,
            &denied,
            reason,
            sizeof(reason),
            &new_cfg)) {
        Serial.println("[ONBOARD] Warning: Malformed onboarding status payload");
        return;
    }

    if (!is_for_me) {
        return;  // Shared topic message for another device
    }

    if (denied) {
        Serial.printf("[ONBOARD] DENIED by gateway: reason='%s'\n", reason);
        mqttHandlerEnterDeniedBackoff();
        return;
    }

    if (authenticated) {
        if (nvsConfigSave(&new_cfg)) {
            Serial.printf("[ONBOARD] Authenticated & saved to NVS (hb_timeout=%lu s)\n",
                          static_cast<unsigned long>(new_cfg.hb_timeout_s));
            mqttHandlerApplyProvisioning(&new_cfg);
        } else {
            Serial.println("[ONBOARD] Error: Failed to save provisioning config to NVS");
        }
    }
}

static void handleDownlinkMessage(const AppQueues* queues,
                                  const MqttReceivedMessage* rx_msg) {
    Serial.printf("[RX] Downlink Topic='%s' (%u bytes @ %lu ms): %s\n",
                  rx_msg->topic,
                  static_cast<unsigned int>(rx_msg->length),
                  static_cast<unsigned long>(rx_msg->received_at_ms),
                  rx_msg->payload);

    RelayCommand cmd;
    memset(&cmd, 0, sizeof(cmd));
    cmd.is_toggle = false;
    cmd.force_publish = true;

    if (!payloadParseRelayCommand(rx_msg->payload, cmd.relays)) {
        Serial.println("[RX] Warning: Invalid downlink relay command ignored");
        return;
    }

    if (xQueueSend(queues->relay_trigger_queue, &cmd, 0) != pdPASS) {
        Serial.println("[RX] Warning: relay_trigger_queue full, command dropped");
    }
}

static void rxHandlerTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    if (queues == nullptr ||
        queues->mqtt_received_data_queue == nullptr ||
        queues->relay_trigger_queue == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    DeviceIdentity id;
    mqttHandlerGetIdentity(&id);

    MqttReceivedMessage rx_msg;
    bool btn_pressing = false;
    uint32_t btn_press_start_ms = 0UL;
    char serial_buf[SERIAL_CMD_BUF_LEN] = {0};
    size_t serial_idx = 0U;

    Serial.printf("[RX] Running on Core %d (hold BOOT 3s or send FACTORY_RESET to clear NVS)\n",
                  xPortGetCoreID());

    for (;;) {
        handleFactoryResetInputs(
            millis(), &btn_pressing, &btn_press_start_ms, serial_buf, &serial_idx);

        if (xQueueReceive(queues->mqtt_received_data_queue,
                          &rx_msg,
                          pdMS_TO_TICKS(50)) == pdTRUE) {
            if (strcmp(rx_msg.topic, MQTT_ONBOARDING_STATUS_TOPIC) == 0) {
                handleOnboardingMessage(&id, &rx_msg);
            } else {
                handleDownlinkMessage(queues, &rx_msg);
            }
        }

        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

bool rxHandlerStartTask(AppQueues* queues) {
    if (queues == nullptr ||
        queues->mqtt_received_data_queue == nullptr ||
        queues->relay_trigger_queue == nullptr) {
        return false;
    }

    const BaseType_t created = xTaskCreatePinnedToCore(
        rxHandlerTask,
        "rx_handler_task",
        RX_TASK_STACK_SIZE,
        queues,
        RX_TASK_PRIORITY,
        nullptr,
        RX_TASK_CORE);

    return created == pdPASS;
}

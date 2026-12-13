#include "relay_status.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <time.h>

#include "credentials.h"
#include "mqtt_handler.h"
#include "ntp_sync.h"
#include "payload.h"
#include "pinouts.h"
#include "relay_trigger_task.h"

static constexpr uint32_t RELAY_STATUS_TASK_STACK_SIZE = 4096U;
static constexpr UBaseType_t RELAY_STATUS_TASK_PRIORITY = 1U;
static constexpr BaseType_t RELAY_STATUS_TASK_CORE = 1;

static TaskHandle_t s_status_task_handle = nullptr;

static uint32_t computeHeartbeatIntervalMs(uint32_t hb_timeout_s) {
    if (hb_timeout_s == 0U) {
        return HEARTBEAT_DEFAULT_INTERVAL_MS;
    }
    const uint32_t half_timeout_ms = (hb_timeout_s * 1000UL) / 2UL;
    uint32_t interval =
        (half_timeout_ms < HEARTBEAT_DEFAULT_INTERVAL_MS)
            ? half_timeout_ms
            : HEARTBEAT_DEFAULT_INTERVAL_MS;
    if (interval < 5000UL) {
        interval = 5000UL;
    }
    return interval;
}

static bool enqueuePublishMessage(QueueHandle_t pub_queue, const MqttPublishMessage* msg) {
    MqttPublishMessage dropped;
    if (xQueueSend(pub_queue, msg, 0) == pdPASS) {
        return true;
    }
    if (xQueueReceive(pub_queue, &dropped, 0) == pdPASS) {
        return xQueueSend(pub_queue, msg, 0) == pdPASS;
    }
    return false;
}

void relayStatusNotifyPublish(void) {
    if (s_status_task_handle != nullptr) {
        xTaskNotifyGive(s_status_task_handle);
    }
}

static void relayStatusTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    if (queues == nullptr || queues->mqtt_publish_queue == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    DeviceIdentity id;
    ProvisionedConfig cfg;
    uint8_t relay_states[NUM_RELAY_CHANNELS] = {0U, 0U, 0U, 0U};
    RelayStatusData status_data;
    MqttPublishMessage pub_msg;

    uint32_t last_heartbeat_ms = millis();
    bool was_operational = false;
    bool first_hb_pending = true;
    bool first_status_pending = true;
    bool led_state = false;

    Serial.printf("[RELAY-STATUS] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        const uint32_t notified = ulTaskNotifyTake(pdTRUE, pdMS_TO_TICKS(50));
        const bool operational_now =
            mqttHandlerIsOperationalConnected() && ntpSyncIsSynced();

        if (!operational_now) {
            was_operational = false;
            first_hb_pending = true;
            first_status_pending = true;
            continue;
        }

        if (!was_operational) {
            was_operational = true;
            mqttHandlerGetIdentity(&id);
            mqttHandlerGetConfig(&cfg);
            first_hb_pending = true;
            first_status_pending = true;
        }

        const uint32_t now_ms = millis();
        const int64_t epoch_now = static_cast<int64_t>(time(nullptr));
        const uint32_t hb_interval_ms = computeHeartbeatIntervalMs(cfg.hb_timeout_s);

        const bool hb_elapsed =
            static_cast<uint32_t>(now_ms - last_heartbeat_ms) >= hb_interval_ms;

        if (first_hb_pending || hb_elapsed) {
            first_hb_pending = false;
            last_heartbeat_ms = now_ms;

            if (payloadBuildHeartbeat(&id, cfg.t_heartbeat, epoch_now, &pub_msg)) {
                if (enqueuePublishMessage(queues->mqtt_publish_queue, &pub_msg)) {
                    Serial.printf("[HEARTBEAT] Queued (%u bytes): %s\n",
                                  static_cast<unsigned int>(pub_msg.length),
                                  pub_msg.payload);
                }
            }
        }

        if (first_status_pending || (notified > 0U)) {
            first_status_pending = false;

            relayStatusGetSnapshot(relay_states);
            if (payloadPopulateRelayStatus(relay_states, &id, epoch_now, &status_data) &&
                payloadBuildRelayStatusJson(&status_data, cfg.t_uplink, &pub_msg)) {
                if (enqueuePublishMessage(queues->mqtt_publish_queue, &pub_msg)) {
                    Serial.printf("[RELAY-STATUS] Queued (%u bytes): %s\n",
                                  static_cast<unsigned int>(pub_msg.length),
                                  pub_msg.payload);
                }

                led_state = !led_state;
                digitalWrite(PIN_STATUS_LED, led_state ? HIGH : LOW);
            } else {
                Serial.println("[RELAY-STATUS] Error: JSON serialization failed");
            }
        }
    }
}

bool relayStatusStartTask(AppQueues* queues) {
    if (queues == nullptr || queues->mqtt_publish_queue == nullptr) {
        return false;
    }

    const BaseType_t created = xTaskCreatePinnedToCore(
        relayStatusTask,
        "relay_status_task",
        RELAY_STATUS_TASK_STACK_SIZE,
        queues,
        RELAY_STATUS_TASK_PRIORITY,
        &s_status_task_handle,
        RELAY_STATUS_TASK_CORE);

    return created == pdPASS;
}

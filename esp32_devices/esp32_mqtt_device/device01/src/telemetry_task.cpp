#include "telemetry_task.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <time.h>

#include "credentials.h"
#include "mqtt_handler.h"
#include "ntp_sync.h"
#include "payload.h"
#include "pinouts.h"
#include "variables.h"

static constexpr uint32_t TELEMETRY_TASK_STACK_SIZE = 4096U;
static constexpr UBaseType_t TELEMETRY_TASK_PRIORITY = 1U;
static constexpr BaseType_t TELEMETRY_TASK_CORE = 1;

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

static void telemetryTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    if (queues == nullptr || queues->mqtt_publish_queue == nullptr) {
        vTaskDelete(nullptr);
        return;
    }

    DeviceIdentity id;
    ProvisionedConfig cfg;
    SensorVariables sensor_vars;
    TelemetryData telemetry;
    MqttPublishMessage pub_msg;

    variablesInitDefaults(&sensor_vars);

    uint32_t last_telemetry_ms = millis();
    uint32_t last_heartbeat_ms = millis();
    bool was_operational = false;
    bool first_hb_pending = true;
    bool first_telemetry_pending = true;
    bool led_state = false;

    Serial.printf("[TELEMETRY] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        const bool operational_now =
            mqttHandlerIsOperationalConnected() && ntpSyncIsSynced();

        if (!operational_now) {
            was_operational = false;
            first_hb_pending = true;
            first_telemetry_pending = true;
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        if (!was_operational) {
            was_operational = true;
            mqttHandlerGetIdentity(&id);
            mqttHandlerGetConfig(&cfg);
            first_hb_pending = true;
            first_telemetry_pending = true;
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

        const bool telemetry_elapsed =
            static_cast<uint32_t>(now_ms - last_telemetry_ms) >= TELEMETRY_PUBLISH_INTERVAL_MS;

        if (first_telemetry_pending || telemetry_elapsed) {
            first_telemetry_pending = false;
            last_telemetry_ms = now_ms;

            variablesGetSnapshot(&sensor_vars);
            if (sensor_vars.humidity < 0 || sensor_vars.distance < 0) {
                Serial.println("[TELEMETRY] Note: sensor defaults are -1 (unattached); sensor_v1 expects humidity 0..100, distance 0..100000");
            }

            if (payloadPopulateTelemetry(&sensor_vars, &id, epoch_now, &telemetry) &&
                payloadBuildTelemetryJson(&telemetry, cfg.t_uplink, &pub_msg)) {
                if (enqueuePublishMessage(queues->mqtt_publish_queue, &pub_msg)) {
                    Serial.printf("[TELEMETRY] Queued (%u bytes): %s\n",
                                  static_cast<unsigned int>(pub_msg.length),
                                  pub_msg.payload);
                }

                led_state = !led_state;
                digitalWrite(PIN_STATUS_LED, led_state ? HIGH : LOW);
            } else {
                Serial.println("[TELEMETRY] Error: JSON serialization failed");
            }
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

bool telemetryStartTask(AppQueues* queues) {
    if (queues == nullptr || queues->mqtt_publish_queue == nullptr) {
        return false;
    }

    const BaseType_t created = xTaskCreatePinnedToCore(
        telemetryTask,
        "telemetry_task",
        TELEMETRY_TASK_STACK_SIZE,
        queues,
        TELEMETRY_TASK_PRIORITY,
        nullptr,
        TELEMETRY_TASK_CORE);

    return created == pdPASS;
}

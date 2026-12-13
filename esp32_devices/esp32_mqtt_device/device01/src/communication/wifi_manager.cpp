#include "wifi_manager.h"

#include <Arduino.h>
#include <WiFi.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "credentials.h"

static constexpr uint32_t WIFI_TASK_STACK_SIZE = 4096U;
static constexpr UBaseType_t WIFI_TASK_PRIORITY = 1U;
static constexpr BaseType_t WIFI_TASK_CORE = 0;

static portMUX_TYPE s_wifi_mux = portMUX_INITIALIZER_UNLOCKED;
static bool s_is_connected = false;
static uint32_t s_connected_since_ms = 0UL;

bool wifiTimingIsWaitElapsed(bool is_connected,
                             uint32_t connected_since_ms,
                             uint32_t now_ms,
                             uint32_t wait_ms) {
    if (!is_connected) {
        return false;
    }
    return static_cast<uint32_t>(now_ms - connected_since_ms) >= wait_ms;
}

bool wifiManagerIsConnected(void) {
    bool connected = false;
    portENTER_CRITICAL(&s_wifi_mux);
    connected = s_is_connected;
    portEXIT_CRITICAL(&s_wifi_mux);
    return connected;
}

bool wifiManagerIsReadyForMqtt(uint32_t now_ms) {
    bool connected = false;
    uint32_t since_ms = 0UL;

    portENTER_CRITICAL(&s_wifi_mux);
    connected = s_is_connected;
    since_ms = s_connected_since_ms;
    portEXIT_CRITICAL(&s_wifi_mux);

    return wifiTimingIsWaitElapsed(connected, since_ms, now_ms, MQTT_WAIT_AFTER_WIFI_MS);
}

static void wifiManagerTask(void* pvParameters) {
    (void)pvParameters;

    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(false);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

    uint32_t last_attempt_ms = millis();
    bool prev_connected = false;

    Serial.printf("[WIFI] Core %d: Connecting to SSID '%s'\n",
                  xPortGetCoreID(),
                  WIFI_SSID);

    for (;;) {
        const uint32_t now_ms = millis();
        const bool connected_now = (WiFi.status() == WL_CONNECTED);

        if (connected_now) {
            if (!prev_connected) {
                portENTER_CRITICAL(&s_wifi_mux);
                s_is_connected = true;
                s_connected_since_ms = now_ms;
                portEXIT_CRITICAL(&s_wifi_mux);

                prev_connected = true;
                const IPAddress ip = WiFi.localIP();
                Serial.printf("[WIFI] Connected! IP=%u.%u.%u.%u, waiting %lu ms before MQTT\n",
                              ip[0],
                              ip[1],
                              ip[2],
                              ip[3],
                              static_cast<unsigned long>(MQTT_WAIT_AFTER_WIFI_MS));
            }
        } else {
            if (prev_connected) {
                portENTER_CRITICAL(&s_wifi_mux);
                s_is_connected = false;
                s_connected_since_ms = 0UL;
                portEXIT_CRITICAL(&s_wifi_mux);

                prev_connected = false;
                Serial.println("[WIFI] Disconnected from AP");
            }

            if (static_cast<uint32_t>(now_ms - last_attempt_ms) >= WIFI_RECONNECT_INTERVAL_MS) {
                last_attempt_ms = now_ms;
                Serial.println("[WIFI] Attempting non-blocking reconnect...");
                WiFi.disconnect(false);
                WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
            }
        }

        vTaskDelay(pdMS_TO_TICKS(100));
    }
}

bool wifiManagerStartTask(void) {
    const BaseType_t created = xTaskCreatePinnedToCore(
        wifiManagerTask,
        "wifi_mgr_task",
        WIFI_TASK_STACK_SIZE,
        nullptr,
        WIFI_TASK_PRIORITY,
        nullptr,
        WIFI_TASK_CORE);

    return created == pdPASS;
}

#include "ntp_sync.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <time.h>

#include "credentials.h"
#include "wifi_manager.h"

static constexpr uint32_t NTP_TASK_STACK_SIZE = 3072U;
static constexpr UBaseType_t NTP_TASK_PRIORITY = 1U;
static constexpr BaseType_t NTP_TASK_CORE = 0;

static portMUX_TYPE s_ntp_mux = portMUX_INITIALIZER_UNLOCKED;
static bool s_is_synced = false;

bool ntpSyncIsSynced(void) {
    bool synced = false;
    portENTER_CRITICAL(&s_ntp_mux);
    synced = s_is_synced;
    portEXIT_CRITICAL(&s_ntp_mux);
    return synced;
}

static void ntpSyncTask(void* pvParameters) {
    (void)pvParameters;

    bool sntp_started = false;
    uint32_t last_config_ms = 0UL;

    Serial.printf("[NTP] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        const uint32_t now_ms = millis();

        if (!wifiManagerIsConnected()) {
            sntp_started = false;
            vTaskDelay(pdMS_TO_TICKS(200));
            continue;
        }

        const time_t epoch_now = time(nullptr);
        if (static_cast<int64_t>(epoch_now) >= NTP_MIN_VALID_EPOCH) {
            if (!ntpSyncIsSynced()) {
                portENTER_CRITICAL(&s_ntp_mux);
                s_is_synced = true;
                portEXIT_CRITICAL(&s_ntp_mux);

                struct tm timeinfo;
                gmtime_r(&epoch_now, &timeinfo);
                Serial.printf("[NTP] Time synced: %04d-%02d-%02d %02d:%02d:%02d UTC\n",
                              timeinfo.tm_year + 1900,
                              timeinfo.tm_mon + 1,
                              timeinfo.tm_mday,
                              timeinfo.tm_hour,
                              timeinfo.tm_min,
                              timeinfo.tm_sec);
            }
            vTaskDelay(pdMS_TO_TICKS(1000));
            continue;
        }

        const bool retry_elapsed =
            static_cast<uint32_t>(now_ms - last_config_ms) >= NTP_RETRY_INTERVAL_MS;

        if (!sntp_started || retry_elapsed) {
            sntp_started = true;
            last_config_ms = now_ms;
            configTime(NTP_GMT_OFFSET_SEC,
                       NTP_DAYLIGHT_OFFSET_SEC,
                       NTP_SERVER_PRIMARY,
                       NTP_SERVER_SECONDARY,
                       NTP_SERVER_TERTIARY);
            Serial.println("[NTP] Requested SNTP time sync...");
        }

        vTaskDelay(pdMS_TO_TICKS(200));
    }
}

bool ntpSyncStartTask(void) {
    const BaseType_t created = xTaskCreatePinnedToCore(
        ntpSyncTask,
        "ntp_sync_task",
        NTP_TASK_STACK_SIZE,
        nullptr,
        NTP_TASK_PRIORITY,
        nullptr,
        NTP_TASK_CORE);

    return created == pdPASS;
}

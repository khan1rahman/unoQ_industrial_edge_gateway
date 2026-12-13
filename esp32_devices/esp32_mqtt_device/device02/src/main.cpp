#include <Arduino.h>
#include <esp_mac.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>
#include <string.h>

#include "button_task.h"
#include "credentials.h"
#include "esp_structs.h"
#include "mqtt_handler.h"
#include "ntp_sync.h"
#include "nvs_config.h"
#include "payload.h"
#include "pinouts.h"
#include "queues.h"
#include "relay_status.h"
#include "relay_trigger_task.h"
#include "rx_handler_task.h"
#include "wifi_manager.h"

static AppQueues g_app_queues = {nullptr, nullptr, nullptr};
static DeviceIdentity g_device_identity;
static ProvisionedConfig g_provisioned_cfg;

void setup(void) {
    Serial.begin(115200);

    // Initialize relay outputs to safe OFF [0, 0, 0, 0] before WiFi/MQTT startup
    relayHardwareInit();
    buttonHardwareInit();

    pinMode(PIN_STATUS_LED, OUTPUT);
    digitalWrite(PIN_STATUS_LED, LOW);
    pinMode(PIN_FACTORY_RESET_BTN, INPUT_PULLUP);

    uint8_t sta_mac[6] = {0};
    memset(&g_device_identity, 0, sizeof(g_device_identity));
    if (esp_read_mac(sta_mac, ESP_MAC_WIFI_STA) != ESP_OK ||
        !payloadDeriveIdentity(sta_mac, &g_device_identity)) {
        Serial.println("[BOOT] FATAL: Failed to read factory STA MAC");
        return;
    }

    const bool has_nvs = nvsConfigLoad(&g_provisioned_cfg);
    const DeviceMode initial_mode =
        has_nvs ? DeviceMode::OPERATIONAL : DeviceMode::PROVISIONING;

    Serial.printf("\n[BOOT] device_id='%s' mac='%s' mode=%s\n",
                  g_device_identity.device_id,
                  g_device_identity.mac_colon,
                  has_nvs ? "OPERATIONAL (NVS)" : "PROVISIONING");

    if (!queuesInit(&g_app_queues)) {
        Serial.println("[BOOT] FATAL: Failed to initialize FreeRTOS queues");
        return;
    }

    // Core 0: Communication tasks (WiFi + NTP Sync + MQTT Subscribe + MQTT Publish)
    if (!wifiManagerStartTask()) {
        Serial.println("[BOOT] ERROR: Failed to start WiFi manager task");
    }
    if (!ntpSyncStartTask()) {
        Serial.println("[BOOT] ERROR: Failed to start NTP sync task");
    }
    if (!mqttHandlerStartTasks(&g_app_queues, &g_device_identity, &g_provisioned_cfg, initial_mode)) {
        Serial.println("[BOOT] ERROR: Failed to start MQTT handler tasks");
    }

    // Core 1: Hardware handling & application tasks
    if (!relayTriggerStartTask(&g_app_queues)) {
        Serial.println("[BOOT] ERROR: Failed to start relay_trigger_task");
    }
    if (!buttonStartTask(&g_app_queues)) {
        Serial.println("[BOOT] ERROR: Failed to start button_task");
    }
    if (!relayStatusStartTask(&g_app_queues)) {
        Serial.println("[BOOT] ERROR: Failed to start relay_status_task");
    }
    if (!rxHandlerStartTask(&g_app_queues)) {
        Serial.println("[BOOT] ERROR: Failed to start rx_handler_task");
    }

    Serial.println("[BOOT] All tasks initialized");
}

void loop(void) {
    vTaskDelay(pdMS_TO_TICKS(1000));
}

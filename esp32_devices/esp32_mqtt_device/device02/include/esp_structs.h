#ifndef ESP_STRUCTS_H
#define ESP_STRUCTS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef ARDUINO
#include <freertos/FreeRTOS.h>
#include <freertos/queue.h>
#else
typedef void* QueueHandle_t;
#endif

#include "pinouts.h"

static constexpr size_t DEVICE_ID_MAX_LEN = 32U;
static constexpr size_t MAC_STR_MAX_LEN = 20U;
static constexpr size_t DEVICE_TYPE_MAX_LEN = 24U;
static constexpr size_t DEVICE_LOCATION_MAX_LEN = 48U;
static constexpr size_t MQTT_CRED_MAX_LEN = 64U;
static constexpr size_t MQTT_TOPIC_MAX_LEN = 128U;
static constexpr size_t MQTT_PAYLOAD_MAX_LEN = 768U;
static constexpr size_t MQTT_QUEUE_LENGTH = 10U;
static constexpr size_t RELAY_QUEUE_LENGTH = 16U;

/**
 * @brief Device provisioning/runtime lifecycle mode.
 */
enum class DeviceMode : uint8_t {
    PROVISIONING = 0U,
    OPERATIONAL = 1U,
    DENIED_BACKOFF = 2U
};

/**
 * @brief Hardware-derived ESP32 identity used during onboarding and telemetry.
 */
struct DeviceIdentity {
    char device_id[DEVICE_ID_MAX_LEN];  // "4ch_relay_v1_<12_lowercase_hex_mac>"
    char mac_colon[MAC_STR_MAX_LEN];    // "<aa:bb:cc:dd:ee:ff>"
};

/**
 * @brief Provisioning parameters persisted in NVS namespace "unoq_cfg".
 */
struct ProvisionedConfig {
    bool provisioned;
    char mqtt_user[MQTT_CRED_MAX_LEN];
    char mqtt_pass[MQTT_CRED_MAX_LEN];
    char t_heartbeat[MQTT_TOPIC_MAX_LEN];
    char t_status[MQTT_TOPIC_MAX_LEN];
    char t_uplink[MQTT_TOPIC_MAX_LEN];
    char t_downlink[MQTT_TOPIC_MAX_LEN];
    uint32_t hb_timeout_s;
};

/**
 * @brief Command sent via relay_trigger_queue to relay_trigger_task.
 *        For non-toggle commands, relays[i] is -1 (untouched), 0 (OFF), or 1 (ON).
 */
struct RelayCommand {
    bool is_toggle;
    uint8_t channel;
    int8_t relays[NUM_RELAY_CHANNELS];
    bool force_publish;
};

/**
 * @brief Relay status snapshot used for 4ch_relay_module uplink JSON serialization.
 */
struct RelayStatusData {
    char device_id[DEVICE_ID_MAX_LEN];
    char device_type[DEVICE_TYPE_MAX_LEN];
    char device_location[DEVICE_LOCATION_MAX_LEN];
    int64_t timestamp;
    uint8_t relay_status[NUM_RELAY_CHANNELS];
};

/**
 * @brief Outbound MQTT message passed through mqtt_publish_queue.
 */
struct MqttPublishMessage {
    char topic[MQTT_TOPIC_MAX_LEN];
    char payload[MQTT_PAYLOAD_MAX_LEN];
    uint16_t length;
    bool retained;
};

/**
 * @brief Inbound MQTT message passed through mqtt_received_data_queue.
 */
struct MqttReceivedMessage {
    char topic[MQTT_TOPIC_MAX_LEN];
    char payload[MQTT_PAYLOAD_MAX_LEN];
    uint16_t length;
    uint32_t received_at_ms;
};

/**
 * @brief Shared inter-task communication queues passed by pointer to tasks.
 */
struct AppQueues {
    QueueHandle_t mqtt_publish_queue;
    QueueHandle_t mqtt_received_data_queue;
    QueueHandle_t relay_trigger_queue;
};

#endif  // ESP_STRUCTS_H

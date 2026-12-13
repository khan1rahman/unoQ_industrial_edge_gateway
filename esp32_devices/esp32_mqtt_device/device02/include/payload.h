#ifndef PAYLOAD_H
#define PAYLOAD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_structs.h"

/**
 * @brief Derives hardware DeviceIdentity ("4ch_relay_v1_<12hex>" and
 *        "aa:bb:cc:dd:ee:ff") from a 6-byte Wi-Fi STA MAC address.
 */
bool payloadDeriveIdentity(const uint8_t* mac, DeviceIdentity* out_id);

/**
 * @brief Builds the Phase A onboarding request payload on unoq_gateway/request/onboarding/.
 */
bool payloadBuildOnboardingRequest(const DeviceIdentity* id,
                                   const char* factory_token,
                                   MqttPublishMessage* out_msg);

/**
 * @brief Builds the Phase B LWT offline JSON string for MQTT CONNECT.
 */
bool payloadBuildLwtOffline(const DeviceIdentity* id,
                            char* out_buf,
                            size_t out_size);

/**
 * @brief Builds the Phase B LWT online JSON message (retained) for topics.lwt.
 */
bool payloadBuildLwtOnline(const DeviceIdentity* id,
                           const char* topic,
                           MqttPublishMessage* out_msg);

/**
 * @brief Builds the Phase B heartbeat JSON message for topics.heartbeat.
 */
bool payloadBuildHeartbeat(const DeviceIdentity* id,
                           const char* topic,
                           int64_t timestamp,
                           MqttPublishMessage* out_msg);

/**
 * @brief Populates a RelayStatusData struct from current relay states,
 *        DeviceIdentity, and Unix timestamp.
 */
bool payloadPopulateRelayStatus(const uint8_t relay_states[NUM_RELAY_CHANNELS],
                                const DeviceIdentity* id,
                                int64_t timestamp,
                                RelayStatusData* out_data);

/**
 * @brief Serializes RelayStatusData into a 4ch_relay_module JSON MQTT publish message.
 */
bool payloadBuildRelayStatusJson(const RelayStatusData* data,
                                 const char* topic,
                                 MqttPublishMessage* out_msg);

/**
 * @brief Parses an incoming onboarding status message via ArduinoJson.
 */
bool payloadParseOnboardingResponse(const char* raw_json,
                                    const char* expected_device_id,
                                    bool* out_is_for_this_device,
                                    bool* out_authenticated,
                                    bool* out_denied,
                                    char* out_reason,
                                    size_t reason_size,
                                    ProvisionedConfig* out_cfg);

/**
 * @brief Parses and validates a downlink {"relay1":"on"|"off", ...} command payload.
 *        Sets out_relays[i] to 1 ("on"), 0 ("off"), or -1 (absent/invalid).
 * @return true if at least one valid "relay1".."relay4" key was parsed.
 */
bool payloadParseRelayCommand(const char* raw_json,
                              int8_t out_relays[NUM_RELAY_CHANNELS]);

#endif  // PAYLOAD_H

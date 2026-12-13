#ifndef PAYLOAD_H
#define PAYLOAD_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "esp_structs.h"
#include "variables.h"

/**
 * @brief Derives hardware DeviceIdentity ("sensor_<12hex>" and "aa:bb:cc:dd:ee:ff")
 *        from a 6-byte Wi-Fi STA MAC address.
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
 * @brief Builds the Phase B heartbeat JSON message for topics.heartbeat.
 */
bool payloadBuildHeartbeat(const DeviceIdentity* id,
                           const char* topic,
                           int64_t timestamp,
                           MqttPublishMessage* out_msg);

/**
 * @brief Populates a TelemetryData struct from SensorVariables, DeviceIdentity,
 *        metadata defaults, and decimal Unix timestamp.
 */
bool payloadPopulateTelemetry(const SensorVariables* vars,
                              const DeviceIdentity* id,
                              int64_t timestamp,
                              TelemetryData* out_data);

/**
 * @brief Serializes TelemetryData into a sensor_v1 JSON MQTT publish message.
 */
bool payloadBuildTelemetryJson(const TelemetryData* data,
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

#endif  // PAYLOAD_H

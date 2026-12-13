#include "payload.h"

#include <ArduinoJson.h>
#include <stdio.h>
#include <string.h>
#include <strings.h>

#include "credentials.h"
#include "nvs_config.h"

static void copyBoundedCString(char* dst, size_t dst_size, const char* src) {
    if (dst == nullptr || dst_size == 0U) {
        return;
    }
    if (src == nullptr) {
        dst[0] = '\0';
        return;
    }
    strncpy(dst, src, dst_size - 1U);
    dst[dst_size - 1U] = '\0';
}

bool payloadDeriveIdentity(const uint8_t* mac, DeviceIdentity* out_id) {
    if (mac == nullptr || out_id == nullptr) {
        return false;
    }

    const int id_len = snprintf(
        out_id->device_id,
        sizeof(out_id->device_id),
        "%s_%02x%02x%02x%02x%02x%02x",
        DEVICE_ID_PREFIX,
        static_cast<unsigned int>(mac[0]),
        static_cast<unsigned int>(mac[1]),
        static_cast<unsigned int>(mac[2]),
        static_cast<unsigned int>(mac[3]),
        static_cast<unsigned int>(mac[4]),
        static_cast<unsigned int>(mac[5]));

    const int mac_len = snprintf(
        out_id->mac_colon,
        sizeof(out_id->mac_colon),
        "%02x:%02x:%02x:%02x:%02x:%02x",
        static_cast<unsigned int>(mac[0]),
        static_cast<unsigned int>(mac[1]),
        static_cast<unsigned int>(mac[2]),
        static_cast<unsigned int>(mac[3]),
        static_cast<unsigned int>(mac[4]),
        static_cast<unsigned int>(mac[5]));

    if (id_len < 0 || static_cast<size_t>(id_len) >= sizeof(out_id->device_id) ||
        mac_len < 0 || static_cast<size_t>(mac_len) >= sizeof(out_id->mac_colon)) {
        memset(out_id, 0, sizeof(*out_id));
        return false;
    }

    return true;
}

bool payloadBuildOnboardingRequest(const DeviceIdentity* id,
                                   const char* factory_token,
                                   MqttPublishMessage* out_msg) {
    if (id == nullptr || factory_token == nullptr || out_msg == nullptr) {
        return false;
    }
    if (id->device_id[0] == '\0' || id->mac_colon[0] == '\0' || factory_token[0] == '\0') {
        return false;
    }

    copyBoundedCString(out_msg->topic, sizeof(out_msg->topic), MQTT_ONBOARDING_REQUEST_TOPIC);
    out_msg->retained = false;

    const int written = snprintf(
        out_msg->payload,
        sizeof(out_msg->payload),
        "{\"device_id\":\"%s\",\"device_type\":\"%s\",\"payload_schema\":\"%s\","
        "\"mac_id\":\"%s\",\"factory_token\":\"%s\"}",
        id->device_id,
        ONBOARDING_DEVICE_TYPE,
        PAYLOAD_SCHEMA,
        id->mac_colon,
        factory_token);

    if (written < 0 || static_cast<size_t>(written) >= sizeof(out_msg->payload)) {
        out_msg->payload[0] = '\0';
        out_msg->length = 0U;
        return false;
    }

    out_msg->length = static_cast<uint16_t>(written);
    return true;
}

bool payloadBuildLwtOffline(const DeviceIdentity* id,
                            char* out_buf,
                            size_t out_size) {
    if (id == nullptr || out_buf == nullptr || out_size == 0U || id->device_id[0] == '\0') {
        return false;
    }

    const int written = snprintf(
        out_buf,
        out_size,
        "{\"device_id\":\"%s\",\"status\":\"offline\"}",
        id->device_id);

    if (written < 0 || static_cast<size_t>(written) >= out_size) {
        out_buf[0] = '\0';
        return false;
    }

    return true;
}

bool payloadBuildLwtOnline(const DeviceIdentity* id,
                           const char* topic,
                           MqttPublishMessage* out_msg) {
    if (id == nullptr || topic == nullptr || out_msg == nullptr) {
        return false;
    }
    if (id->device_id[0] == '\0' || topic[0] == '\0' || strlen(topic) >= sizeof(out_msg->topic)) {
        return false;
    }

    copyBoundedCString(out_msg->topic, sizeof(out_msg->topic), topic);
    out_msg->retained = MQTT_LWT_RETAIN;

    const int written = snprintf(
        out_msg->payload,
        sizeof(out_msg->payload),
        "{\"device_id\":\"%s\",\"status\":\"online\"}",
        id->device_id);

    if (written < 0 || static_cast<size_t>(written) >= sizeof(out_msg->payload)) {
        out_msg->payload[0] = '\0';
        out_msg->length = 0U;
        return false;
    }

    out_msg->length = static_cast<uint16_t>(written);
    return true;
}

bool payloadBuildHeartbeat(const DeviceIdentity* id,
                           const char* topic,
                           int64_t timestamp,
                           MqttPublishMessage* out_msg) {
    if (id == nullptr || topic == nullptr || out_msg == nullptr) {
        return false;
    }
    if (id->device_id[0] == '\0' || topic[0] == '\0' || strlen(topic) >= sizeof(out_msg->topic)) {
        return false;
    }

    copyBoundedCString(out_msg->topic, sizeof(out_msg->topic), topic);
    out_msg->retained = false;

    const int written = snprintf(
        out_msg->payload,
        sizeof(out_msg->payload),
        "{\"device_id\":\"%s\",\"timestamp\":%lld}",
        id->device_id,
        static_cast<long long>(timestamp));

    if (written < 0 || static_cast<size_t>(written) >= sizeof(out_msg->payload)) {
        out_msg->payload[0] = '\0';
        out_msg->length = 0U;
        return false;
    }

    out_msg->length = static_cast<uint16_t>(written);
    return true;
}

bool payloadPopulateRelayStatus(const uint8_t relay_states[NUM_RELAY_CHANNELS],
                                const DeviceIdentity* id,
                                int64_t timestamp,
                                RelayStatusData* out_data) {
    if (relay_states == nullptr || id == nullptr || out_data == nullptr) {
        return false;
    }

    copyBoundedCString(out_data->device_id, sizeof(out_data->device_id), id->device_id);
    copyBoundedCString(out_data->device_type, sizeof(out_data->device_type), UPLINK_DEVICE_TYPE);
    copyBoundedCString(out_data->device_location, sizeof(out_data->device_location), DEVICE_LOCATION);
    out_data->timestamp = timestamp;
    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        out_data->relay_status[i] = (relay_states[i] != 0U) ? 1U : 0U;
    }
    return true;
}

bool payloadBuildRelayStatusJson(const RelayStatusData* data,
                                 const char* topic,
                                 MqttPublishMessage* out_msg) {
    if (data == nullptr || topic == nullptr || out_msg == nullptr) {
        return false;
    }

    if (topic[0] == '\0' || strlen(topic) >= sizeof(out_msg->topic)) {
        return false;
    }

    copyBoundedCString(out_msg->topic, sizeof(out_msg->topic), topic);
    out_msg->retained = true;

    const int written = snprintf(
        out_msg->payload,
        sizeof(out_msg->payload),
        "{\"device_id\":\"%s\",\"device_type\":\"%s\",\"device_location\":\"%s\","
        "\"timestamp\":%lld,\"relay_status\":[%u,%u,%u,%u]}",
        data->device_id,
        data->device_type,
        data->device_location,
        static_cast<long long>(data->timestamp),
        static_cast<unsigned int>(data->relay_status[0]),
        static_cast<unsigned int>(data->relay_status[1]),
        static_cast<unsigned int>(data->relay_status[2]),
        static_cast<unsigned int>(data->relay_status[3]));

    if (written < 0 || static_cast<size_t>(written) >= sizeof(out_msg->payload)) {
        out_msg->payload[0] = '\0';
        out_msg->length = 0U;
        return false;
    }

    out_msg->length = static_cast<uint16_t>(written);
    return true;
}

bool payloadParseOnboardingResponse(const char* raw_json,
                                    const char* expected_device_id,
                                    bool* out_is_for_this_device,
                                    bool* out_authenticated,
                                    bool* out_denied,
                                    char* out_reason,
                                    size_t reason_size,
                                    ProvisionedConfig* out_cfg) {
    if (raw_json == nullptr || expected_device_id == nullptr ||
        out_is_for_this_device == nullptr || out_authenticated == nullptr ||
        out_denied == nullptr || out_cfg == nullptr) {
        return false;
    }

    *out_is_for_this_device = false;
    *out_authenticated = false;
    *out_denied = false;
    if (out_reason != nullptr && reason_size > 0U) {
        out_reason[0] = '\0';
    }
    memset(out_cfg, 0, sizeof(*out_cfg));

    JsonDocument doc;
    const DeserializationError err = deserializeJson(doc, raw_json);
    if (err) {
        return false;
    }

    const char* msg_device_id = doc["device_id"] | "";
    if (strcmp(msg_device_id, expected_device_id) != 0) {
        return true;  // Valid JSON, belongs to another device on shared topic
    }

    *out_is_for_this_device = true;
    const char* status = doc["status"] | "";

    if (strcmp(status, "denied") == 0) {
        *out_denied = true;
        const char* reason = doc["reason"] | "unknown";
        copyBoundedCString(out_reason, reason_size, reason);
        return true;
    }

    if (strcmp(status, "authenticated") == 0) {
        out_cfg->provisioned = true;
        copyBoundedCString(out_cfg->mqtt_user, sizeof(out_cfg->mqtt_user), doc["mqtt_username"] | "");
        copyBoundedCString(out_cfg->mqtt_pass, sizeof(out_cfg->mqtt_pass), doc["mqtt_password"] | "");
        out_cfg->hb_timeout_s = doc["heartbeat_timeout_sec"] | 60UL;

        JsonObjectConst topics = doc["topics"];
        if (!topics.isNull()) {
            copyBoundedCString(out_cfg->t_heartbeat, sizeof(out_cfg->t_heartbeat), topics["heartbeat"] | "");

            const char* lwt_topic = topics["lwt"] | "";
            if (lwt_topic[0] == '\0') {
                lwt_topic = topics["status"] | "";
            }
            copyBoundedCString(out_cfg->t_status, sizeof(out_cfg->t_status), lwt_topic);

            copyBoundedCString(out_cfg->t_uplink, sizeof(out_cfg->t_uplink), topics["uplink"] | "");
            copyBoundedCString(out_cfg->t_downlink, sizeof(out_cfg->t_downlink), topics["downlink"] | "");
        }

        if (!nvsConfigIsValid(out_cfg)) {
            memset(out_cfg, 0, sizeof(*out_cfg));
            return false;
        }

        *out_authenticated = true;
        return true;
    }

    return false;
}

bool payloadParseRelayCommand(const char* raw_json,
                              int8_t out_relays[NUM_RELAY_CHANNELS]) {
    if (raw_json == nullptr || out_relays == nullptr) {
        return false;
    }

    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        out_relays[i] = -1;
    }

    JsonDocument doc;
    const DeserializationError err = deserializeJson(doc, raw_json);
    if (err || !doc.is<JsonObject>()) {
        return false;
    }

    static constexpr const char* RELAY_KEYS[NUM_RELAY_CHANNELS] = {
        "relay1",
        "relay2",
        "relay3",
        "relay4"
    };

    uint8_t valid_count = 0U;
    for (uint8_t i = 0U; i < NUM_RELAY_CHANNELS; ++i) {
        JsonVariantConst elem = doc[RELAY_KEYS[i]];
        if (!elem.is<const char*>()) {
            continue;
        }
        const char* val = elem.as<const char*>();
        if (val == nullptr) {
            continue;
        }
        if (strcasecmp(val, "on") == 0) {
            out_relays[i] = 1;
            ++valid_count;
        } else if (strcasecmp(val, "off") == 0) {
            out_relays[i] = 0;
            ++valid_count;
        }
    }

    return valid_count > 0U;
}

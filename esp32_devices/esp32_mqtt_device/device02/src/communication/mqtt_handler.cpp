#include "mqtt_handler.h"

#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFiClientSecure.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include <string.h>

#include "certs.h"
#include "credentials.h"
#include "ntp_sync.h"
#include "payload.h"
#include "pinouts.h"
#include "wifi_manager.h"

static constexpr uint32_t MQTT_SUB_TASK_STACK_SIZE = 10240U;
static constexpr uint32_t MQTT_PUB_TASK_STACK_SIZE = 6144U;
static constexpr UBaseType_t MQTT_TASK_PRIORITY = 1U;
static constexpr BaseType_t MQTT_TASK_CORE = 0;
static constexpr uint16_t MQTT_CLIENT_BUFFER_SIZE = 1024U;
static constexpr uint32_t TLS_HANDSHAKE_TIMEOUT_SEC = 10U;
static constexpr uint32_t TLS_SOCKET_TIMEOUT_SEC = 5U;

/**
 * @brief WiFiClientSecure wrapper that passes the server's DNS SAN when
 *        connecting to an IPv4 literal, because mbedTLS 2.x ignores IP SANs.
 */
class TlsMqttClient : public WiFiClientSecure {
public:
    using WiFiClientSecure::connect;

    explicit TlsMqttClient(const char* tls_server_name)
        : m_tls_server_name(tls_server_name) {}

    int connect(const char* host, uint16_t port) override {
        IPAddress addr;
        if (m_tls_server_name != nullptr &&
            m_tls_server_name[0] != '\0' &&
            host != nullptr &&
            addr.fromString(host)) {
            return WiFiClientSecure::connect(
                addr, port, m_tls_server_name, _CA_cert, _cert, _private_key);
        }
        return WiFiClientSecure::connect(host, port);
    }

    int connect(const char* host, uint16_t port, int32_t timeout) override {
        _timeout = timeout;
        return connect(host, port);
    }

private:
    const char* m_tls_server_name;
};

static TlsMqttClient s_wifi_client(MQTT_TLS_SERVER_NAME);
static PubSubClient s_mqtt_client(s_wifi_client);
static SemaphoreHandle_t s_mqtt_mutex = nullptr;
static AppQueues* s_queues = nullptr;

static portMUX_TYPE s_state_mux = portMUX_INITIALIZER_UNLOCKED;
static DeviceIdentity s_identity;
static ProvisionedConfig s_cfg;
static DeviceMode s_mode = DeviceMode::PROVISIONING;
static DeviceMode s_session_mode = DeviceMode::PROVISIONING;
static bool s_force_reconnect = false;
static volatile bool s_mqtt_connected = false;

static void mqttOnMessageReceived(char* topic, byte* payload, unsigned int length) {
    if (s_queues == nullptr || s_queues->mqtt_received_data_queue == nullptr) {
        return;
    }

    MqttReceivedMessage rx_msg;
    memset(&rx_msg, 0, sizeof(rx_msg));

    if (topic != nullptr) {
        strncpy(rx_msg.topic, topic, sizeof(rx_msg.topic) - 1U);
        rx_msg.topic[sizeof(rx_msg.topic) - 1U] = '\0';
    }

    const size_t max_copy = sizeof(rx_msg.payload) - 1U;
    const size_t copy_len = (length < max_copy) ? length : max_copy;
    if (payload != nullptr && copy_len > 0U) {
        memcpy(rx_msg.payload, payload, copy_len);
    }
    rx_msg.payload[copy_len] = '\0';
    rx_msg.length = static_cast<uint16_t>(copy_len);
    rx_msg.received_at_ms = millis();

    if (xQueueSend(s_queues->mqtt_received_data_queue, &rx_msg, 0) != pdPASS) {
        Serial.println("[MQTT] Warning: mqtt_received_data_queue full, message dropped");
    }
}

bool mqttHandlerIsConnected(void) {
    return s_mqtt_connected;
}

bool mqttHandlerIsOperationalConnected(void) {
    if (!s_mqtt_connected) {
        return false;
    }
    bool op_ready = false;
    portENTER_CRITICAL(&s_state_mux);
    op_ready = (s_mode == DeviceMode::OPERATIONAL) &&
               (s_session_mode == DeviceMode::OPERATIONAL);
    portEXIT_CRITICAL(&s_state_mux);
    return op_ready;
}

DeviceMode mqttHandlerGetMode(void) {
    DeviceMode mode;
    portENTER_CRITICAL(&s_state_mux);
    mode = s_mode;
    portEXIT_CRITICAL(&s_state_mux);
    return mode;
}

bool mqttHandlerGetIdentity(DeviceIdentity* out_id) {
    if (out_id == nullptr) {
        return false;
    }
    portENTER_CRITICAL(&s_state_mux);
    *out_id = s_identity;
    portEXIT_CRITICAL(&s_state_mux);
    return true;
}

bool mqttHandlerGetConfig(ProvisionedConfig* out_cfg) {
    if (out_cfg == nullptr) {
        return false;
    }
    portENTER_CRITICAL(&s_state_mux);
    *out_cfg = s_cfg;
    portEXIT_CRITICAL(&s_state_mux);
    return true;
}

void mqttHandlerApplyProvisioning(const ProvisionedConfig* new_cfg) {
    if (new_cfg == nullptr) {
        return;
    }
    portENTER_CRITICAL(&s_state_mux);
    s_cfg = *new_cfg;
    s_mode = DeviceMode::OPERATIONAL;
    s_force_reconnect = true;
    portEXIT_CRITICAL(&s_state_mux);

    if (s_queues != nullptr && s_queues->mqtt_publish_queue != nullptr) {
        xQueueReset(s_queues->mqtt_publish_queue);
    }
    Serial.println("[MQTT] Provisioning applied; switching to OPERATIONAL mode");
}

void mqttHandlerEnterDeniedBackoff(void) {
    portENTER_CRITICAL(&s_state_mux);
    s_mode = DeviceMode::DENIED_BACKOFF;
    s_force_reconnect = true;
    portEXIT_CRITICAL(&s_state_mux);
    Serial.println("[MQTT] Device DENIED by gateway; entering backoff mode");
}

static bool mqttConnectSession(DeviceMode mode,
                               const DeviceIdentity* id,
                               const ProvisionedConfig* cfg,
                               int* out_rc) {
    bool connected = false;

    if (mode == DeviceMode::PROVISIONING) {
        // Phase A: NO LWT allowed because role_onboarding_relay permits only onboarding topics.
        connected = s_mqtt_client.connect(
            id->device_id,
            MQTT_ONBOARDING_USERNAME,
            MQTT_ONBOARDING_PASSWORD);

        if (connected) {
            s_mqtt_client.subscribe(MQTT_ONBOARDING_STATUS_TOPIC, 1U);
            Serial.printf("[MQTT] Connected (PROVISIONING) to %s:%u, subscribed '%s'\n",
                          MQTT_BROKER_HOST,
                          static_cast<unsigned int>(MQTT_BROKER_PORT),
                          MQTT_ONBOARDING_STATUS_TOPIC);
        }
    } else if (mode == DeviceMode::OPERATIONAL) {
        char lwt_payload[96] = {0};
        if (!payloadBuildLwtOffline(id, lwt_payload, sizeof(lwt_payload))) {
            return false;
        }

        connected = s_mqtt_client.connect(
            id->device_id,
            cfg->mqtt_user,
            cfg->mqtt_pass,
            cfg->t_status,
            MQTT_LWT_QOS,
            MQTT_LWT_RETAIN,
            lwt_payload);

        if (connected) {
            MqttPublishMessage online_msg;
            if (payloadBuildLwtOnline(id, cfg->t_status, &online_msg)) {
                s_mqtt_client.publish(
                    online_msg.topic,
                    reinterpret_cast<const uint8_t*>(online_msg.payload),
                    online_msg.length,
                    online_msg.retained);
            }
            s_mqtt_client.subscribe(cfg->t_downlink, 1U);
            Serial.printf("[MQTT] Connected (OPERATIONAL) as '%s', subscribed '%s'\n",
                          cfg->mqtt_user,
                          cfg->t_downlink);
        }
    }

    if (out_rc != nullptr) {
        *out_rc = s_mqtt_client.state();
    }

    if (!connected) {
        const int state_rc = s_mqtt_client.state();
        if (state_rc == MQTT_CONNECT_FAILED) {
            char tls_err[128] = {0};
            const int err_code = s_wifi_client.lastError(tls_err, sizeof(tls_err));
            Serial.printf("[MQTT] Connect failed (mode=%u), rc=%d, tls_err=%d (%s)\n",
                          static_cast<unsigned int>(mode),
                          state_rc,
                          err_code,
                          tls_err);
        } else {
            Serial.printf("[MQTT] Connect rejected by broker (mode=%u), rc=%d\n",
                          static_cast<unsigned int>(mode),
                          state_rc);
        }
    }

    return connected;
}

static void enqueueOnboardingRequest(const DeviceIdentity* id) {
    if (s_queues == nullptr || s_queues->mqtt_publish_queue == nullptr) {
        return;
    }

    MqttPublishMessage req_msg;
    if (payloadBuildOnboardingRequest(id, FACTORY_ONBOARDING_TOKEN, &req_msg)) {
        if (xQueueSend(s_queues->mqtt_publish_queue, &req_msg, 0) == pdPASS) {
            Serial.printf("[ONBOARD] Queued onboarding request on '%s'\n", req_msg.topic);
        } else {
            Serial.println("[ONBOARD] Warning: publish queue full");
        }
    } else {
        Serial.println("[ONBOARD] Error: Failed to build onboarding request");
    }
}

static void mqttSubscribeTask(void* pvParameters) {
    (void)pvParameters;

    uint32_t last_reconnect_ms = 0UL;
    uint32_t last_onboard_req_ms = 0UL;
    uint32_t reconnect_backoff_ms = MQTT_RECONNECT_INTERVAL_MS;
    bool first_attempt_pending = true;
    bool onboard_req_pending = true;

    Serial.printf("[MQTT-SUB] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        const uint32_t now_ms = millis();

        DeviceMode mode_now;
        DeviceIdentity id_now;
        ProvisionedConfig cfg_now;
        bool force_reconnect = false;

        portENTER_CRITICAL(&s_state_mux);
        mode_now = s_mode;
        id_now = s_identity;
        cfg_now = s_cfg;
        force_reconnect = s_force_reconnect;
        if (force_reconnect) {
            s_force_reconnect = false;
        }
        portEXIT_CRITICAL(&s_state_mux);

        if (force_reconnect && xSemaphoreTake(s_mqtt_mutex, pdMS_TO_TICKS(100)) == pdTRUE) {
            if (s_mqtt_client.connected()) {
                s_mqtt_client.disconnect();
            }
            s_mqtt_connected = false;
            first_attempt_pending = true;
            onboard_req_pending = true;
            reconnect_backoff_ms = MQTT_RECONNECT_INTERVAL_MS;
            xSemaphoreGive(s_mqtt_mutex);
        }

        if (mode_now == DeviceMode::DENIED_BACKOFF) {
            if (s_mqtt_connected && xSemaphoreTake(s_mqtt_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                if (s_mqtt_client.connected()) {
                    s_mqtt_client.disconnect();
                }
                s_mqtt_connected = false;
                xSemaphoreGive(s_mqtt_mutex);
            }
            vTaskDelay(pdMS_TO_TICKS(500));
            continue;
        }

        const bool transport_ready =
            wifiManagerIsReadyForMqtt(now_ms) && ntpSyncIsSynced();

        if (!transport_ready) {
            if (s_mqtt_connected && xSemaphoreTake(s_mqtt_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
                if (s_mqtt_client.connected()) {
                    s_mqtt_client.disconnect();
                }
                s_mqtt_connected = false;
                xSemaphoreGive(s_mqtt_mutex);
            }
            first_attempt_pending = true;
            onboard_req_pending = true;
            vTaskDelay(pdMS_TO_TICKS(100));
            continue;
        }

        if (xSemaphoreTake(s_mqtt_mutex, pdMS_TO_TICKS(50)) == pdTRUE) {
            if (s_mqtt_client.connected()) {
                s_mqtt_client.loop();
                s_mqtt_connected = s_mqtt_client.connected();

                if (s_mqtt_connected && mode_now == DeviceMode::PROVISIONING) {
                    const bool retry_onboard =
                        static_cast<uint32_t>(now_ms - last_onboard_req_ms) >= ONBOARDING_RETRY_INTERVAL_MS;
                    if (onboard_req_pending || retry_onboard) {
                        onboard_req_pending = false;
                        last_onboard_req_ms = now_ms;
                        enqueueOnboardingRequest(&id_now);
                    }
                }
            } else {
                s_mqtt_connected = false;
                const bool interval_elapsed =
                    static_cast<uint32_t>(now_ms - last_reconnect_ms) >= reconnect_backoff_ms;

                if (first_attempt_pending || interval_elapsed) {
                    first_attempt_pending = false;
                    last_reconnect_ms = now_ms;
                    int rc = 0;
                    const bool connected = mqttConnectSession(mode_now, &id_now, &cfg_now, &rc);
                    s_mqtt_connected = connected;

                    if (connected) {
                        portENTER_CRITICAL(&s_state_mux);
                        s_session_mode = mode_now;
                        portEXIT_CRITICAL(&s_state_mux);

                        reconnect_backoff_ms = MQTT_RECONNECT_INTERVAL_MS;
                        onboard_req_pending = true;
                    } else if (rc == MQTT_CONNECT_UNAUTHORIZED) {
                        reconnect_backoff_ms = MQTT_UNAUTHORIZED_BACKOFF_MS;
                        Serial.printf("[MQTT] rc=5 Not authorized; backing off %lu ms\n",
                                      static_cast<unsigned long>(reconnect_backoff_ms));
                    } else {
                        reconnect_backoff_ms = MQTT_RECONNECT_INTERVAL_MS;
                    }
                }
            }
            xSemaphoreGive(s_mqtt_mutex);
        }

        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

static void mqttPublishTask(void* pvParameters) {
    AppQueues* queues = static_cast<AppQueues*>(pvParameters);
    MqttPublishMessage pub_msg;
    MqttPublishMessage discarded;

    Serial.printf("[MQTT-PUB] Running on Core %d\n", xPortGetCoreID());

    for (;;) {
        if (queues != nullptr &&
            queues->mqtt_publish_queue != nullptr &&
            s_mqtt_connected &&
            xQueuePeek(queues->mqtt_publish_queue, &pub_msg, pdMS_TO_TICKS(20)) == pdTRUE) {

            DeviceMode session_mode;
            portENTER_CRITICAL(&s_state_mux);
            session_mode = s_session_mode;
            portEXIT_CRITICAL(&s_state_mux);

            if (session_mode == DeviceMode::PROVISIONING &&
                strcmp(pub_msg.topic, MQTT_ONBOARDING_REQUEST_TOPIC) != 0) {
                xQueueReceive(queues->mqtt_publish_queue, &discarded, 0);
                vTaskDelay(pdMS_TO_TICKS(10));
                continue;
            }

            if (xSemaphoreTake(s_mqtt_mutex, pdMS_TO_TICKS(100)) == pdTRUE) {
                bool published = false;
                if (s_mqtt_client.connected()) {
                    published = s_mqtt_client.publish(
                        pub_msg.topic,
                        reinterpret_cast<const uint8_t*>(pub_msg.payload),
                        pub_msg.length,
                        pub_msg.retained);
                }
                xSemaphoreGive(s_mqtt_mutex);

                if (published) {
                    xQueueReceive(queues->mqtt_publish_queue, &discarded, 0);
                    Serial.printf("[MQTT-PUB] Published (%u bytes) to '%s'\n",
                                  static_cast<unsigned int>(pub_msg.length),
                                  pub_msg.topic);
                } else {
                    Serial.println("[MQTT-PUB] Publish failed, will retry");
                }
            }
        }

        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

bool mqttHandlerStartTasks(AppQueues* queues,
                           const DeviceIdentity* identity,
                           const ProvisionedConfig* initial_cfg,
                           DeviceMode initial_mode) {
    if (queues == nullptr ||
        identity == nullptr ||
        initial_cfg == nullptr ||
        queues->mqtt_publish_queue == nullptr ||
        queues->mqtt_received_data_queue == nullptr) {
        return false;
    }

    s_queues = queues;
    portENTER_CRITICAL(&s_state_mux);
    s_identity = *identity;
    s_cfg = *initial_cfg;
    s_mode = initial_mode;
    s_session_mode = initial_mode;
    s_force_reconnect = false;
    portEXIT_CRITICAL(&s_state_mux);

    s_mqtt_mutex = xSemaphoreCreateMutex();
    if (s_mqtt_mutex == nullptr) {
        return false;
    }

    s_wifi_client.setCACert(MQTT_ROOT_CA);
    s_wifi_client.setHandshakeTimeout(TLS_HANDSHAKE_TIMEOUT_SEC);
    s_wifi_client.setTimeout(TLS_SOCKET_TIMEOUT_SEC);

    s_mqtt_client.setServer(MQTT_BROKER_HOST, MQTT_BROKER_PORT);
    s_mqtt_client.setCallback(mqttOnMessageReceived);
    s_mqtt_client.setBufferSize(MQTT_CLIENT_BUFFER_SIZE);

    const BaseType_t sub_created = xTaskCreatePinnedToCore(
        mqttSubscribeTask,
        "mqtt_sub_task",
        MQTT_SUB_TASK_STACK_SIZE,
        queues,
        MQTT_TASK_PRIORITY,
        nullptr,
        MQTT_TASK_CORE);

    const BaseType_t pub_created = xTaskCreatePinnedToCore(
        mqttPublishTask,
        "mqtt_pub_task",
        MQTT_PUB_TASK_STACK_SIZE,
        queues,
        MQTT_TASK_PRIORITY,
        nullptr,
        MQTT_TASK_CORE);

    return (sub_created == pdPASS) && (pub_created == pdPASS);
}

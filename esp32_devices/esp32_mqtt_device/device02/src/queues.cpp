#include "queues.h"

bool queuesInit(AppQueues* queues) {
    if (queues == nullptr) {
        return false;
    }

    queues->mqtt_publish_queue =
        xQueueCreate(MQTT_QUEUE_LENGTH, sizeof(MqttPublishMessage));
    queues->mqtt_received_data_queue =
        xQueueCreate(MQTT_QUEUE_LENGTH, sizeof(MqttReceivedMessage));
    queues->relay_trigger_queue =
        xQueueCreate(RELAY_QUEUE_LENGTH, sizeof(RelayCommand));

    return (queues->mqtt_publish_queue != nullptr) &&
           (queues->mqtt_received_data_queue != nullptr) &&
           (queues->relay_trigger_queue != nullptr);
}

#include "queues.h"

bool queuesInit(AppQueues* queues) {
    if (queues == nullptr) {
        return false;
    }

    queues->mqtt_publish_queue =
        xQueueCreate(MQTT_QUEUE_LENGTH, sizeof(MqttPublishMessage));
    queues->mqtt_received_data_queue =
        xQueueCreate(MQTT_QUEUE_LENGTH, sizeof(MqttReceivedMessage));

    return (queues->mqtt_publish_queue != nullptr) &&
           (queues->mqtt_received_data_queue != nullptr);
}

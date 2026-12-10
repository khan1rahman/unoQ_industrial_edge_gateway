# Cloud Connector (Planned AWS IoT Core Integration)

## Planned Alert & Sensor Failure Pipeline

When AWS IoT Core integration is implemented in the cloud stage:

1. **Gateway Alert Monitoring:** `unoQ_gateway` already detects `-1` sensor-fault sentinels (without routing failed `-1` readings into SQLite or InfluxDB) and publishes structured `active` / `resolved` alerts locally to `unoq_gateway/alerts/<device_id>`.
2. **AWS IoT Core Publishing:** `cloud_connector` will publish sensor-fault alerts and device offline/heartbeat-timeout alerts from the gateway to a dedicated AWS IoT Core MQTT alert topic (e.g., `unoq/<gateway_id>/alerts/<device_id>`).
3. **AWS IoT Rules Engine & Lambda:** A dedicated AWS IoT Rules Engine SQL rule will monitor the alert topic and trigger a specialized AWS Lambda function to evaluate alert payloads (`alert_type`, `state`, `faulty_sensors`, `severity`) and execute cloud alerting/notification/DynamoDB state actions.

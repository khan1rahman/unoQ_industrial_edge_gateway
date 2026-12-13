#include <Arduino.h>

#include "hardware_io.h"
#include "modbus_slave.h"

void setup(void) {
    Serial.begin(115200);
    Serial.println("\n[BOOT] ESP32 Modbus RTU Slave (device03) starting...");

    hardwareIoInit();
    modbusSlaveInit();

    Serial.println("[BOOT] Initialization complete");
}

void loop(void) {
    modbusSlaveLoop();
}

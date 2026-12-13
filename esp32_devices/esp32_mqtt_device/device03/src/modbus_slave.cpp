#include "modbus_slave.h"

#include <Arduino.h>
#include <ModbusRTU.h>
#include <math.h>

#include "hardware_io.h"
#include "modbus_config.h"
#include "pinouts.h"

static ModbusRTU s_mb;
static uint32_t s_last_update_ms = 0UL;

// Initial demo sensor values (can be replaced with real sensor drivers)
static uint16_t s_demo_temp_x10 = 265U;      // 26.5 C
static uint16_t s_demo_humidity_x10 = 620U;  // 62.0 %
static uint16_t s_demo_distance_mm = 1200U;  // 1200 mm

static uint16_t onCoilWrite(TRegister* reg, uint16_t val) {
    if (reg == nullptr) {
        return val;
    }
    const uint16_t addr = reg->address.address;
    const bool on = (val != 0U);

    if (addr < NUM_COIL_CHANNELS) {
        hardwareIoSetCoil(static_cast<uint8_t>(addr), on);
        Serial.printf("[MODBUS] FC05 Coil %u (GPIO %u) -> %s\n",
                      static_cast<unsigned int>(addr),
                      static_cast<unsigned int>(COIL_PINS[addr]),
                      on ? "ON" : "OFF");
    }
    return val;
}

static uint16_t onSetpointWrite(TRegister* reg, uint16_t val) {
    (void)reg;
    hardwareIoSetSetpoint(val);
    Serial.printf("[MODBUS] FC06 Hreg %u (Setpoint) -> %u\n",
                  static_cast<unsigned int>(HREG_SETPOINT),
                  static_cast<unsigned int>(val));
    return val;
}

static uint16_t buildStatusWord(void) {
    // Upper byte: 0x01 = slave healthy; lower nibble: current coil bitmask
    return static_cast<uint16_t>(0x0100U | (hardwareIoGetCoilMask() & 0x000FU));
}

void modbusSlaveInit(void) {
    Serial2.begin(MODBUS_BAUD_RATE, MODBUS_SERIAL_CONFIG, PIN_MODBUS_RX, PIN_MODBUS_TX);

#if MODBUS_USE_RS485
    s_mb.begin(&Serial2, PIN_MODBUS_DE_RE);
#else
    s_mb.begin(&Serial2);
#endif

    s_mb.slave(MODBUS_SLAVE_ID);

    // Holding Registers (FC03 Read / FC06 Write)
    s_mb.addHreg(HREG_TEMP_X10, s_demo_temp_x10);
    s_mb.addHreg(HREG_HUMIDITY_X10, s_demo_humidity_x10);
    s_mb.addHreg(HREG_DISTANCE_MM, s_demo_distance_mm);
    s_mb.addHreg(HREG_SETPOINT, hardwareIoGetSetpoint());
    s_mb.onSetHreg(HREG_SETPOINT, onSetpointWrite);

    // Input Registers (FC04 Read-Only)
    s_mb.addIreg(IREG_UPTIME_SEC, 0U);
    s_mb.addIreg(IREG_STATUS_WORD, buildStatusWord());

    // Coils (FC01 Read / FC05 Write)
    s_mb.addCoil(COIL_BASE_ADDR, false, NUM_COIL_CHANNELS);
    s_mb.onSetCoil(COIL_BASE_ADDR, onCoilWrite, NUM_COIL_CHANNELS);

    s_last_update_ms = millis();

    Serial.printf("[MODBUS] Slave ID=%u ready on Serial2 (RX=%u, TX=%u, %lu bps 8N1, mode=%s)\n",
                  static_cast<unsigned int>(MODBUS_SLAVE_ID),
                  static_cast<unsigned int>(PIN_MODBUS_RX),
                  static_cast<unsigned int>(PIN_MODBUS_TX),
                  static_cast<unsigned long>(MODBUS_BAUD_RATE),
                  MODBUS_USE_RS485 ? "RS485" : "UART_TTL");
}

void modbusSlaveLoop(void) {
    s_mb.task();

    const uint32_t now_ms = millis();
    if (static_cast<uint32_t>(now_ms - s_last_update_ms) >= TELEMETRY_UPDATE_INTERVAL_MS) {
        s_last_update_ms = now_ms;

        const uint16_t uptime_sec = static_cast<uint16_t>((now_ms / 1000UL) % 65535UL);
        const float phase = static_cast<float>(now_ms / 1000UL) * 0.1f;

        s_demo_temp_x10 = static_cast<uint16_t>(265.0f + 25.0f * sinf(phase));
        s_demo_humidity_x10 = static_cast<uint16_t>(625.0f + 75.0f * cosf(phase * 0.7f));
        s_demo_distance_mm = static_cast<uint16_t>(1200.0f + 400.0f * sinf(phase * 0.5f));

        s_mb.Ireg(IREG_UPTIME_SEC, uptime_sec);
        s_mb.Ireg(IREG_STATUS_WORD, buildStatusWord());

        s_mb.Hreg(HREG_TEMP_X10, s_demo_temp_x10);
        s_mb.Hreg(HREG_HUMIDITY_X10, s_demo_humidity_x10);
        s_mb.Hreg(HREG_DISTANCE_MM, s_demo_distance_mm);
    }
}

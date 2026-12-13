#ifndef MODBUS_CONFIG_H
#define MODBUS_CONFIG_H

#include <Arduino.h>
#include <stdint.h>

// ============================================================================
// Modbus RTU Transport & Register Map Configuration
// ============================================================================

// Set to 0 for Option A (direct 3.3V UART TTL), 1 for Option B (RS485 DE/RE)
#define MODBUS_USE_RS485 0

static constexpr uint32_t MODBUS_BAUD_RATE = 9600UL;
static constexpr uint32_t MODBUS_SERIAL_CONFIG = SERIAL_8N1;
static constexpr uint8_t MODBUS_SLAVE_ID = 1U;

// Periodic non-blocking telemetry/uptime update interval (ms)
static constexpr uint32_t TELEMETRY_UPDATE_INTERVAL_MS = 1000UL;

// Holding Registers (FC03 Read / FC06 Write)
static constexpr uint16_t HREG_TEMP_X10 = 0U;      // e.g. 265 = 26.5 C
static constexpr uint16_t HREG_HUMIDITY_X10 = 1U;  // e.g. 620 = 62.0 %
static constexpr uint16_t HREG_DISTANCE_MM = 2U;   // e.g. distance in mm
static constexpr uint16_t HREG_SETPOINT = 3U;      // writable setpoint/command
static constexpr uint16_t NUM_HOLDING_REGS = 4U;

// Input Registers (FC04 Read-Only)
static constexpr uint16_t IREG_UPTIME_SEC = 0U;    // ESP32 uptime (seconds mod 65535)
static constexpr uint16_t IREG_STATUS_WORD = 1U;   // Diagnostics / status word
static constexpr uint16_t NUM_INPUT_REGS = 2U;

// Coils (FC01 Read / FC05 Write)
static constexpr uint16_t COIL_BASE_ADDR = 0U;

#endif  // MODBUS_CONFIG_H

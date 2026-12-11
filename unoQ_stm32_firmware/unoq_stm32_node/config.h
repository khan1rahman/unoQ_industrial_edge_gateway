#pragma once

#include <Arduino.h>

// -----------------------------------------------------------------------------
// UNO Q STM32U585 Hardware Configuration
// -----------------------------------------------------------------------------
// I2C OLED (SH1106 128x64): uses Wire on D20 (SDA) / D21 (SCL), 3.3V logic.
// Modbus RTU UART: uses Serial1 on D0 (RX) / D1 (TX), 3.3V logic.
// NOTE: Do NOT use Serial2 (reserved internally for arduino-router).
// -----------------------------------------------------------------------------

#define MODBUS_SERIAL          Serial1
constexpr uint32_t MODBUS_BAUD        = 9600;
constexpr uint32_t MODBUS_TIMEOUT_MS  = 250;
constexpr uint16_t MODBUS_MAX_REGS    = 16;

// Set to true when using an RS485 transceiver (e.g. 3.3V MAX3485 / SP3485).
// Keep false for direct 3.3V UART TTL wiring (D0<->TX, D1<->RX, GND<->GND).
constexpr bool     MODBUS_USE_RS485   = false;
constexpr uint8_t  MODBUS_DE_RE_PIN   = 2;  // D2 on UNO Q header

#ifndef PINOUTS_H
#define PINOUTS_H

#include <Arduino.h>
#include <stdint.h>

// ============================================================================
// Hardware Pin Mapping for ESP32 Modbus RTU Slave
// Note: Avoids strapping/flash pins (GPIO 6-11) and Serial0 (GPIO 1, 3).
// ============================================================================

// UART2 for Modbus RTU (3.3V logic to UNO Q D0/D1 or MAX3485/SP3485)
static constexpr uint8_t PIN_MODBUS_RX = 16U;
static constexpr uint8_t PIN_MODBUS_TX = 17U;
static constexpr uint8_t PIN_MODBUS_DE_RE = 4U;  // Used when MODBUS_USE_RS485 == 1

// Coil Output Polarity (set COIL_ACTIVE_HIGH to 1 for active-HIGH, 0 for active-LOW)
#define COIL_ACTIVE_HIGH 1

#if COIL_ACTIVE_HIGH
static constexpr uint8_t COIL_ON_LEVEL = HIGH;
static constexpr uint8_t COIL_OFF_LEVEL = LOW;
#else
static constexpr uint8_t COIL_ON_LEVEL = LOW;
static constexpr uint8_t COIL_OFF_LEVEL = HIGH;
#endif

// Coil GPIOs (Coil 0..3)
// Coil 0 defaults to onboard LED (GPIO 2) for easy bench verification.
static constexpr uint8_t NUM_COIL_CHANNELS = 4U;
static constexpr uint8_t PIN_COIL_0 = 2U;
static constexpr uint8_t PIN_COIL_1 = 25U;
static constexpr uint8_t PIN_COIL_2 = 33U;
static constexpr uint8_t PIN_COIL_3 = 32U;

static constexpr uint8_t COIL_PINS[NUM_COIL_CHANNELS] = {
    PIN_COIL_0,
    PIN_COIL_1,
    PIN_COIL_2,
    PIN_COIL_3
};

#endif  // PINOUTS_H

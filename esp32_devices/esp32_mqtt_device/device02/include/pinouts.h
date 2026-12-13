#ifndef PINOUTS_H
#define PINOUTS_H

#include <Arduino.h>
#include <stdint.h>

// ============================================================================
// Hardware Pin Mapping for ESP32 4-Channel Smart Switch
// Note: Avoids strapping/flash pins (GPIO 6-11).
// ============================================================================

static constexpr uint8_t NUM_RELAY_CHANNELS = 4U;

// Onboard Status LED & Factory Reset Button (BOOT button GPIO 0, active LOW)
static constexpr uint8_t PIN_STATUS_LED = 2U;
static constexpr uint8_t PIN_FACTORY_RESET_BTN = 0U;

// ============================================================================
// Relay Trigger Polarity Configuration
// Set RELAY_ACTIVE_LOW to 1 for active-LOW relay modules (optocoupler LOW = ON)
// Set RELAY_ACTIVE_LOW to 0 for active-HIGH relay modules (HIGH = ON)
// ============================================================================
#define RELAY_ACTIVE_LOW 0

#if RELAY_ACTIVE_LOW
static constexpr uint8_t RELAY_ON_LEVEL = LOW;
static constexpr uint8_t RELAY_OFF_LEVEL = HIGH;
#else
static constexpr uint8_t RELAY_ON_LEVEL = HIGH;
static constexpr uint8_t RELAY_OFF_LEVEL = LOW;
#endif

// Relay GPIO Allocations
static constexpr uint8_t PIN_RELAY_1 = 26U;
static constexpr uint8_t PIN_RELAY_2 = 25U;
static constexpr uint8_t PIN_RELAY_3 = 33U;
static constexpr uint8_t PIN_RELAY_4 = 32U;

static constexpr uint8_t RELAY_PINS[NUM_RELAY_CHANNELS] = {
    PIN_RELAY_1,
    PIN_RELAY_2,
    PIN_RELAY_3,
    PIN_RELAY_4
};

// Pushbutton GPIO Allocations (INPUT_PULLUP; active LOW on press)
// Note: GPIO 35 is input-only on ESP32 without an internal pull-up resistor;
//       ensure an external pull-up resistor is fitted on Button 4 in hardware.
static constexpr uint8_t PIN_BUTTON_1 = 12U;
static constexpr uint8_t PIN_BUTTON_2 = 14U;
static constexpr uint8_t PIN_BUTTON_3 = 27U;
static constexpr uint8_t PIN_BUTTON_4 = 35U;

static constexpr uint8_t BUTTON_PINS[NUM_RELAY_CHANNELS] = {
    PIN_BUTTON_1,
    PIN_BUTTON_2,
    PIN_BUTTON_3,
    PIN_BUTTON_4
};

#endif  // PINOUTS_H

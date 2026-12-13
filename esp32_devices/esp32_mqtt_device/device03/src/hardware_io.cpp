#include "hardware_io.h"

#include <Arduino.h>

static bool s_coil_states[NUM_COIL_CHANNELS] = {false, false, false, false};
static uint16_t s_setpoint = 0U;

void hardwareIoInit(void) {
    for (uint8_t i = 0U; i < NUM_COIL_CHANNELS; ++i) {
        pinMode(COIL_PINS[i], OUTPUT);
        digitalWrite(COIL_PINS[i], COIL_OFF_LEVEL);
        s_coil_states[i] = false;
    }
    s_setpoint = 0U;
}

void hardwareIoSetCoil(uint8_t index, bool on) {
    if (index >= NUM_COIL_CHANNELS) {
        return;
    }
    s_coil_states[index] = on;
    digitalWrite(COIL_PINS[index], on ? COIL_ON_LEVEL : COIL_OFF_LEVEL);
}

uint16_t hardwareIoGetCoilMask(void) {
    uint16_t mask = 0U;
    for (uint8_t i = 0U; i < NUM_COIL_CHANNELS; ++i) {
        if (s_coil_states[i]) {
            mask |= static_cast<uint16_t>(1U << i);
        }
    }
    return mask;
}

void hardwareIoSetSetpoint(uint16_t setpoint) {
    s_setpoint = setpoint;
}

uint16_t hardwareIoGetSetpoint(void) {
    return s_setpoint;
}

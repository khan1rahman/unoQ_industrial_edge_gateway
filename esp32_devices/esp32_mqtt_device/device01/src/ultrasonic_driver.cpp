#include "ultrasonic_driver.h"

#include <Arduino.h>

static constexpr uint32_t ULTRASONIC_TIMEOUT_US = 30000UL;  // ~517 cm max
static constexpr int32_t ULTRASONIC_MIN_CM = 2;
static constexpr int32_t ULTRASONIC_MAX_CM = 450;

void ultrasonicInit(uint8_t trig_pin, uint8_t echo_pin) {
    pinMode(trig_pin, OUTPUT);
    digitalWrite(trig_pin, LOW);
    pinMode(echo_pin, INPUT);
}

bool ultrasonicReadCm(uint8_t trig_pin, uint8_t echo_pin, int32_t* out_distance_cm) {
    if (out_distance_cm == nullptr) {
        return false;
    }

    digitalWrite(trig_pin, LOW);
    delayMicroseconds(2U);
    digitalWrite(trig_pin, HIGH);
    delayMicroseconds(10U);
    digitalWrite(trig_pin, LOW);

    const unsigned long duration_us = pulseIn(echo_pin, HIGH, ULTRASONIC_TIMEOUT_US);
    if (duration_us == 0UL) {
        return false;
    }

    const int32_t distance_cm = static_cast<int32_t>((duration_us + 29UL) / 58UL);
    if (distance_cm < ULTRASONIC_MIN_CM || distance_cm > ULTRASONIC_MAX_CM) {
        return false;
    }

    *out_distance_cm = distance_cm;
    return true;
}

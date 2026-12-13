#ifndef ULTRASONIC_DRIVER_H
#define ULTRASONIC_DRIVER_H

#include <stdbool.h>
#include <stdint.h>

/**
 * @brief Initializes ultrasonic TRIG (OUTPUT LOW) and ECHO (INPUT) GPIOs.
 */
void ultrasonicInit(uint8_t trig_pin, uint8_t echo_pin);

/**
 * @brief Measures distance in centimeters using HC-SR04.
 * @param trig_pin GPIO connected to TRIG.
 * @param echo_pin GPIO connected to ECHO (3.3V level-shifted if 5V module).
 * @param out_distance_cm Pointer to store measured distance in cm.
 * @return true if valid echo within 2..450 cm was received, false on timeout/error.
 */
bool ultrasonicReadCm(uint8_t trig_pin, uint8_t echo_pin, int32_t* out_distance_cm);

#endif  // ULTRASONIC_DRIVER_H

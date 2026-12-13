#ifndef HARDWARE_IO_H
#define HARDWARE_IO_H

#include <stdbool.h>
#include <stdint.h>

#include "pinouts.h"

/**
 * @brief Initializes all coil output GPIOs to safe OFF state.
 */
void hardwareIoInit(void);

/**
 * @brief Drives a coil GPIO (0..NUM_COIL_CHANNELS-1) and updates internal state.
 */
void hardwareIoSetCoil(uint8_t index, bool on);

/**
 * @brief Returns a bitmask of current coil states (bit 0..3).
 */
uint16_t hardwareIoGetCoilMask(void);

/**
 * @brief Stores the latest setpoint value written via FC06.
 */
void hardwareIoSetSetpoint(uint16_t setpoint);

/**
 * @brief Returns the latest setpoint value.
 */
uint16_t hardwareIoGetSetpoint(void);

#endif  // HARDWARE_IO_H

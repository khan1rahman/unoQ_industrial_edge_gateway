#ifndef MODBUS_SLAVE_H
#define MODBUS_SLAVE_H

#include <stdbool.h>

/**
 * @brief Initializes Serial2 and Modbus RTU slave (ID, registers, coils, callbacks).
 */
void modbusSlaveInit(void);

/**
 * @brief Non-blocking loop handler: services mb.task() and periodically updates
 *        Input/Holding registers via millis() without blocking delays.
 */
void modbusSlaveLoop(void);

#endif  // MODBUS_SLAVE_H

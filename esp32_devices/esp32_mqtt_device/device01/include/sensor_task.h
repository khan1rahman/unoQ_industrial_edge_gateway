#ifndef SENSOR_TASK_H
#define SENSOR_TASK_H

#include <stdbool.h>

/**
 * @brief Starts the Core 1 sensor acquisition task (DHT11 + Ultrasonic).
 *        Updates shared SensorVariables (-1 on read failure).
 */
bool sensorStartTask(void);

#endif  // SENSOR_TASK_H

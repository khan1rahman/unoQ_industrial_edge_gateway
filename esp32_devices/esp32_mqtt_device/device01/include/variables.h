#ifndef VARIABLES_H
#define VARIABLES_H

#include <stdint.h>

// ============================================================================
// Sensor Failure Sentinel & Defaults
// If a reading remains -1, the receiving application treats the sensor as failed.
// ============================================================================
static constexpr int32_t SENSOR_VALUE_INVALID = -1;

/**
 * @brief Shared runtime sensor readings populated by sensor drivers (Stage 2+).
 */
struct SensorVariables {
    int32_t temperature;
    int32_t humidity;
    int32_t distance;
};

/**
 * @brief Initializes a SensorVariables struct to default invalid (-1) values.
 */
void variablesInitDefaults(SensorVariables* vars);

/**
 * @brief Thread-safe getter returning a snapshot of current sensor readings.
 */
void variablesGetSnapshot(SensorVariables* out_vars);

/**
 * @brief Thread-safe setter for updating sensor readings from hardware drivers.
 */
void variablesSetReadings(int32_t temperature, int32_t humidity, int32_t distance);

#endif  // VARIABLES_H

#include "variables.h"

#ifdef ARDUINO
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>
static portMUX_TYPE s_vars_mux = portMUX_INITIALIZER_UNLOCKED;
#endif

static SensorVariables s_sensor_vars = {
    SENSOR_VALUE_INVALID,
    SENSOR_VALUE_INVALID,
    SENSOR_VALUE_INVALID,
};

void variablesInitDefaults(SensorVariables* vars) {
    if (vars == nullptr) {
        return;
    }
    vars->temperature = SENSOR_VALUE_INVALID;
    vars->humidity = SENSOR_VALUE_INVALID;
    vars->distance = SENSOR_VALUE_INVALID;
}

void variablesGetSnapshot(SensorVariables* out_vars) {
    if (out_vars == nullptr) {
        return;
    }
#ifdef ARDUINO
    portENTER_CRITICAL(&s_vars_mux);
    *out_vars = s_sensor_vars;
    portEXIT_CRITICAL(&s_vars_mux);
#else
    *out_vars = s_sensor_vars;
#endif
}

void variablesSetReadings(int32_t temperature, int32_t humidity, int32_t distance) {
#ifdef ARDUINO
    portENTER_CRITICAL(&s_vars_mux);
    s_sensor_vars.temperature = temperature;
    s_sensor_vars.humidity = humidity;
    s_sensor_vars.distance = distance;
    portEXIT_CRITICAL(&s_vars_mux);
#else
    s_sensor_vars.temperature = temperature;
    s_sensor_vars.humidity = humidity;
    s_sensor_vars.distance = distance;
#endif
}

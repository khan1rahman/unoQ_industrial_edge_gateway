#include "sensor_task.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/task.h>

#include "dht11_driver.h"
#include "pinouts.h"
#include "ultrasonic_driver.h"
#include "variables.h"

static constexpr uint32_t SENSOR_TASK_STACK_SIZE = 4096U;
static constexpr UBaseType_t SENSOR_TASK_PRIORITY = 1U;
static constexpr BaseType_t SENSOR_TASK_CORE = 1;

// Set to false when physical DHT11 & Ultrasonic hardware are attached.
static constexpr bool SENSOR_SIMULATION_MODE = true;
static constexpr int32_t SIM_TEMPERATURE_C = 29;
static constexpr int32_t SIM_HUMIDITY_PCT = 68;
static constexpr int32_t SIM_DISTANCE_MM = 300;

static constexpr uint32_t DHT11_POLL_INTERVAL_MS = 2500UL;
static constexpr uint32_t ULTRASONIC_POLL_INTERVAL_MS = 1000UL;
static constexpr uint8_t SENSOR_FAIL_THRESHOLD = 2U;

static void sensorTask(void* pvParameters) {
    (void)pvParameters;

    if (SENSOR_SIMULATION_MODE) {
        variablesSetReadings(SIM_TEMPERATURE_C, SIM_HUMIDITY_PCT, SIM_DISTANCE_MM);
        Serial.printf("[SENSOR] Running on Core %d (SIMULATION MODE: temp=%ld, humidity=%ld, distance=%ld mm)\n",
                      xPortGetCoreID(),
                      static_cast<long>(SIM_TEMPERATURE_C),
                      static_cast<long>(SIM_HUMIDITY_PCT),
                      static_cast<long>(SIM_DISTANCE_MM));

        for (;;) {
            variablesSetReadings(SIM_TEMPERATURE_C, SIM_HUMIDITY_PCT, SIM_DISTANCE_MM);
            vTaskDelay(pdMS_TO_TICKS(1000));
        }
    }

    dht11Init(PIN_DHT_SENSOR);
    ultrasonicInit(PIN_ULTRASONIC_TRIG, PIN_ULTRASONIC_ECHO);

    int32_t temperature = SENSOR_VALUE_INVALID;
    int32_t humidity = SENSOR_VALUE_INVALID;
    int32_t distance = SENSOR_VALUE_INVALID;

    uint8_t dht_fail_count = 0U;
    uint8_t us_fail_count = 0U;

    uint32_t last_dht_ms = millis();
    uint32_t last_us_ms = millis();

    Serial.printf("[SENSOR] Running on Core %d (DHT11=GPIO%u, TRIG=GPIO%u, ECHO=GPIO%u)\n",
                  xPortGetCoreID(),
                  static_cast<unsigned int>(PIN_DHT_SENSOR),
                  static_cast<unsigned int>(PIN_ULTRASONIC_TRIG),
                  static_cast<unsigned int>(PIN_ULTRASONIC_ECHO));

    for (;;) {
        const uint32_t now_ms = millis();
        bool updated = false;

        if (static_cast<uint32_t>(now_ms - last_dht_ms) >= DHT11_POLL_INTERVAL_MS) {
            last_dht_ms = now_ms;

            int32_t read_temp = SENSOR_VALUE_INVALID;
            int32_t read_hum = SENSOR_VALUE_INVALID;
            if (dht11Read(PIN_DHT_SENSOR, &read_temp, &read_hum)) {
                dht_fail_count = 0U;
                temperature = read_temp;
                humidity = read_hum;
                updated = true;
            } else {
                if (dht_fail_count < SENSOR_FAIL_THRESHOLD) {
                    ++dht_fail_count;
                }
                if (dht_fail_count >= SENSOR_FAIL_THRESHOLD) {
                    temperature = SENSOR_VALUE_INVALID;
                    humidity = SENSOR_VALUE_INVALID;
                    updated = true;
                    Serial.println("[SENSOR] DHT11 read failed; temp=-1, humidity=-1");
                }
            }
        }

        if (static_cast<uint32_t>(now_ms - last_us_ms) >= ULTRASONIC_POLL_INTERVAL_MS) {
            last_us_ms = now_ms;

            int32_t read_dist = SENSOR_VALUE_INVALID;
            if (ultrasonicReadCm(PIN_ULTRASONIC_TRIG, PIN_ULTRASONIC_ECHO, &read_dist)) {
                us_fail_count = 0U;
                distance = read_dist;
                updated = true;
            } else {
                if (us_fail_count < SENSOR_FAIL_THRESHOLD) {
                    ++us_fail_count;
                }
                if (us_fail_count >= SENSOR_FAIL_THRESHOLD) {
                    distance = SENSOR_VALUE_INVALID;
                    updated = true;
                    Serial.println("[SENSOR] Ultrasonic echo timeout/out-of-range; distance=-1");
                }
            }
        }

        if (updated) {
            variablesSetReadings(temperature, humidity, distance);
        }

        vTaskDelay(pdMS_TO_TICKS(50));
    }
}

bool sensorStartTask(void) {
    const BaseType_t created = xTaskCreatePinnedToCore(
        sensorTask,
        "sensor_task",
        SENSOR_TASK_STACK_SIZE,
        nullptr,
        SENSOR_TASK_PRIORITY,
        nullptr,
        SENSOR_TASK_CORE);

    return created == pdPASS;
}

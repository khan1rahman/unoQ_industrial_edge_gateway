#include "dht11_driver.h"

#include <Arduino.h>
#include <freertos/FreeRTOS.h>
#include <freertos/portmacro.h>
#include <freertos/task.h>
#include <string.h>

static constexpr uint32_t DHT11_START_LOW_MS = 20UL;
static constexpr uint32_t DHT11_EDGE_TIMEOUT_US = 200UL;
static constexpr uint32_t DHT11_BIT_THRESHOLD_US = 45UL;

static portMUX_TYPE s_dht_mux = portMUX_INITIALIZER_UNLOCKED;

static bool measurePulseWidthUs(uint8_t pin,
                                uint8_t level,
                                uint32_t timeout_us,
                                uint32_t* out_us) {
    const uint32_t start_us = micros();
    while (digitalRead(pin) == level) {
        if (static_cast<uint32_t>(micros() - start_us) >= timeout_us) {
            return false;
        }
    }
    if (out_us != nullptr) {
        *out_us = static_cast<uint32_t>(micros() - start_us);
    }
    return true;
}

void dht11Init(uint8_t data_pin) {
    pinMode(data_pin, INPUT_PULLUP);
}

bool dht11Read(uint8_t data_pin, int32_t* out_temperature, int32_t* out_humidity) {
    if (out_temperature == nullptr || out_humidity == nullptr) {
        return false;
    }

    uint8_t raw[5];
    memset(raw, 0, sizeof(raw));

    // Step 1: Host start signal (>= 18ms LOW using FreeRTOS yield, no delay()).
    pinMode(data_pin, OUTPUT);
    digitalWrite(data_pin, LOW);
    vTaskDelay(pdMS_TO_TICKS(DHT11_START_LOW_MS));

    portENTER_CRITICAL(&s_dht_mux);

    digitalWrite(data_pin, HIGH);
    delayMicroseconds(30U);
    pinMode(data_pin, INPUT_PULLUP);
    delayMicroseconds(10U);

    // Step 2: Sensor response handshake (wait for any remaining HIGH, then ~80us LOW, ~80us HIGH).
    if (!measurePulseWidthUs(data_pin, HIGH, DHT11_EDGE_TIMEOUT_US, nullptr) ||
        !measurePulseWidthUs(data_pin, LOW, DHT11_EDGE_TIMEOUT_US, nullptr) ||
        !measurePulseWidthUs(data_pin, HIGH, DHT11_EDGE_TIMEOUT_US, nullptr)) {
        portEXIT_CRITICAL(&s_dht_mux);
        return false;
    }

    // Step 3: Read 40 bits (MSB first).
    for (uint8_t i = 0U; i < 40U; ++i) {
        uint32_t high_us = 0UL;
        if (!measurePulseWidthUs(data_pin, LOW, DHT11_EDGE_TIMEOUT_US, nullptr) ||
            !measurePulseWidthUs(data_pin, HIGH, DHT11_EDGE_TIMEOUT_US, &high_us)) {
            portEXIT_CRITICAL(&s_dht_mux);
            return false;
        }

        raw[i / 8U] <<= 1U;
        if (high_us > DHT11_BIT_THRESHOLD_US) {
            raw[i / 8U] |= 1U;
        }
    }

    portEXIT_CRITICAL(&s_dht_mux);

    // Step 4: Verify 8-bit checksum and sensor_v1 physical bounds.
    const uint8_t checksum =
        static_cast<uint8_t>((raw[0] + raw[1] + raw[2] + raw[3]) & 0xFFU);
    if (checksum != raw[4]) {
        return false;
    }

    if (raw[0] > 100U || raw[2] > 60U) {
        return false;
    }

    *out_humidity = static_cast<int32_t>(raw[0]);
    *out_temperature = static_cast<int32_t>(raw[2]);
    return true;
}

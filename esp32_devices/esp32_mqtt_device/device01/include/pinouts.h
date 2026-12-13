#ifndef PINOUTS_H
#define PINOUTS_H

#include <stdint.h>

// ============================================================================
// Hardware Pin Mapping for ESP32-S WROOM v1.1 (38-pin / 30-pin compatible)
// Note: Avoids strapping/flash pins (GPIO 6-11).
// ============================================================================

// Onboard Status LED & Factory Reset Button (BOOT button GPIO 0, active LOW)
static constexpr uint8_t PIN_STATUS_LED = 2U;
static constexpr uint8_t PIN_FACTORY_RESET_BTN = 0U;

// I2C Bus (Environment / Display Expansion)
static constexpr uint8_t PIN_I2C_SDA = 21U;
static constexpr uint8_t PIN_I2C_SCL = 22U;

// Sensor Interfaces (ESP32-S WROOM v1.1 wired GPIOs)
static constexpr uint8_t PIN_DHT_SENSOR = 4U;
static constexpr uint8_t PIN_ULTRASONIC_TRIG = 26U;
static constexpr uint8_t PIN_ULTRASONIC_ECHO = 25U;
static constexpr uint8_t PIN_SENSOR1_STATUS = 32U;
static constexpr uint8_t PIN_SENSOR2_STATUS = 33U;

// Auxiliary UART2
static constexpr uint8_t PIN_UART2_RX = 16U;
static constexpr uint8_t PIN_UART2_TX = 17U;

// Auxiliary VSPI
static constexpr uint8_t PIN_SPI_SCK = 18U;
static constexpr uint8_t PIN_SPI_MISO = 19U;
static constexpr uint8_t PIN_SPI_MOSI = 23U;
static constexpr uint8_t PIN_SPI_CS = 15U;

#endif  // PINOUTS_H

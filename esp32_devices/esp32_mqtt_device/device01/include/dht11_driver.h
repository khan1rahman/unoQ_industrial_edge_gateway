#ifndef DHT11_DRIVER_H
#define DHT11_DRIVER_H

#include <stdbool.h>
#include <stdint.h>

/**
 * @brief Initializes the DHT11 data GPIO pin.
 */
void dht11Init(uint8_t data_pin);

/**
 * @brief Reads temperature (C) and humidity (%) from a 3-pin DHT11 sensor
 *        without blocking RTOS delay().
 * @param data_pin GPIO connected to DHT11 DATA.
 * @param out_temperature Pointer to store integer temperature in Celsius.
 * @param out_humidity Pointer to store integer relative humidity in %.
 * @return true if checksum and bounds succeeded, false on timeout/error.
 */
bool dht11Read(uint8_t data_pin, int32_t* out_temperature, int32_t* out_humidity);

#endif  // DHT11_DRIVER_H

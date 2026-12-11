#include <Arduino.h>

#include "bridge_module.h"
#include "modbus_module.h"
#include "oled_module.h"

void setup() {
  oled_init();
  modbus_init();
  bridge_init();
}

void loop() {
  oled_render_if_dirty();
  delay(20);
}

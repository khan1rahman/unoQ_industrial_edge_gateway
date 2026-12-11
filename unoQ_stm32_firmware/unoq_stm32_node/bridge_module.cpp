#include "bridge_module.h"

#include <Arduino_RouterBridge.h>

#include "modbus_module.h"
#include "oled_module.h"

static void rpc_update_oled(String payload) {
  oled_set_lines(payload);
}

static String rpc_modbus_cmd(String cmd) {
  return modbus_execute_cmd(cmd);
}

void bridge_init() {
  Bridge.begin();
  delay(500);
  Bridge.provide("update_oled", rpc_update_oled);
  Bridge.provide("modbus_cmd", rpc_modbus_cmd);
}

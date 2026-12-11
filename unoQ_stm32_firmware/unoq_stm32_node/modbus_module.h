#pragma once

#include <Arduino.h>

void modbus_init();

// Executes a compact comma-separated command from RouterBridge and returns:
//   "OK[,val0,val1,...]" or "ERR,<reason>"
// Supported commands:
//   read_holding,<slave_id>,<start_addr>,<count>
//   read_input,<slave_id>,<start_addr>,<count>
//   write_reg,<slave_id>,<addr>,<value>
//   read_coils,<slave_id>,<start_addr>,<count>
//   write_coil,<slave_id>,<addr>,<0|1>
String modbus_execute_cmd(const String& cmd);

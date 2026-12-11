#include "modbus_module.h"
#include "config.h"

namespace {

uint16_t modbus_crc16(const uint8_t* buf, size_t len) {
  uint16_t crc = 0xFFFF;
  for (size_t i = 0; i < len; ++i) {
    crc ^= buf[i];
    for (uint8_t bit = 0; bit < 8; ++bit) {
      if (crc & 0x0001) {
        crc = (crc >> 1) ^ 0xA001;
      } else {
        crc >>= 1;
      }
    }
  }
  return crc;
}

void set_tx_mode(bool tx) {
  if (MODBUS_USE_RS485) {
    digitalWrite(MODBUS_DE_RE_PIN, tx ? HIGH : LOW);
  }
}

void drain_rx() {
  while (MODBUS_SERIAL.available() > 0) {
    MODBUS_SERIAL.read();
  }
}

bool send_and_receive(const uint8_t* req, size_t req_len, uint8_t* resp, size_t expected_len) {
  drain_rx();

  set_tx_mode(true);
  delayMicroseconds(100);
  MODBUS_SERIAL.write(req, req_len);
  MODBUS_SERIAL.flush();
  delayMicroseconds(100);
  set_tx_mode(false);

  size_t idx = 0;
  const uint32_t start_ms = millis();
  while ((millis() - start_ms) < MODBUS_TIMEOUT_MS && idx < expected_len) {
    if (MODBUS_SERIAL.available() > 0) {
      resp[idx++] = static_cast<uint8_t>(MODBUS_SERIAL.read());
      // Check for Modbus exception frame (5 bytes: slave, fc|0x80, exc, crcLo, crcHi)
      if (idx == 5 && (resp[1] & 0x80) != 0) {
        break;
      }
    } else {
      delay(1);
    }
  }

  if (idx < 5) {
    return false;
  }
  if ((resp[1] & 0x80) != 0) {
    const uint16_t rx_crc = static_cast<uint16_t>(resp[3]) | (static_cast<uint16_t>(resp[4]) << 8);
    return rx_crc == modbus_crc16(resp, 3);
  }
  if (idx != expected_len) {
    return false;
  }
  const uint16_t rx_crc = static_cast<uint16_t>(resp[idx - 2]) | (static_cast<uint16_t>(resp[idx - 1]) << 8);
  return rx_crc == modbus_crc16(resp, idx - 2);
}

String read_registers(uint8_t slave, uint8_t fc, uint16_t start_addr, uint16_t count) {
  if (count == 0 || count > MODBUS_MAX_REGS) {
    return "ERR,invalid_count";
  }

  uint8_t req[8];
  req[0] = slave;
  req[1] = fc;
  req[2] = static_cast<uint8_t>(start_addr >> 8);
  req[3] = static_cast<uint8_t>(start_addr & 0xFF);
  req[4] = static_cast<uint8_t>(count >> 8);
  req[5] = static_cast<uint8_t>(count & 0xFF);
  const uint16_t crc = modbus_crc16(req, 6);
  req[6] = static_cast<uint8_t>(crc & 0xFF);
  req[7] = static_cast<uint8_t>(crc >> 8);

  uint8_t resp[5 + MODBUS_MAX_REGS * 2];
  const size_t expected_len = 5 + static_cast<size_t>(count) * 2;
  if (!send_and_receive(req, sizeof(req), resp, expected_len)) {
    return "ERR,timeout_or_crc";
  }
  if (resp[0] != slave) {
    return "ERR,slave_mismatch";
  }
  if ((resp[1] & 0x80) != 0) {
    return "ERR,modbus_exc_" + String(resp[2]);
  }
  if (resp[1] != fc || resp[2] != count * 2) {
    return "ERR,malformed_response";
  }

  String out = "OK";
  for (uint16_t i = 0; i < count; ++i) {
    const uint16_t val = (static_cast<uint16_t>(resp[3 + i * 2]) << 8) | resp[4 + i * 2];
    out += ",";
    out += String(val);
  }
  return out;
}

String write_single_register(uint8_t slave, uint16_t addr, uint16_t value) {
  uint8_t req[8];
  req[0] = slave;
  req[1] = 0x06;
  req[2] = static_cast<uint8_t>(addr >> 8);
  req[3] = static_cast<uint8_t>(addr & 0xFF);
  req[4] = static_cast<uint8_t>(value >> 8);
  req[5] = static_cast<uint8_t>(value & 0xFF);
  const uint16_t crc = modbus_crc16(req, 6);
  req[6] = static_cast<uint8_t>(crc & 0xFF);
  req[7] = static_cast<uint8_t>(crc >> 8);

  uint8_t resp[8];
  if (!send_and_receive(req, sizeof(req), resp, sizeof(resp))) {
    return "ERR,timeout_or_crc";
  }
  if (resp[0] != slave) {
    return "ERR,slave_mismatch";
  }
  if ((resp[1] & 0x80) != 0) {
    return "ERR,modbus_exc_" + String(resp[2]);
  }
  return "OK";
}

String read_coils(uint8_t slave, uint16_t start_addr, uint16_t count) {
  if (count == 0 || count > 32) {
    return "ERR,invalid_count";
  }

  uint8_t req[8];
  req[0] = slave;
  req[1] = 0x01;
  req[2] = static_cast<uint8_t>(start_addr >> 8);
  req[3] = static_cast<uint8_t>(start_addr & 0xFF);
  req[4] = static_cast<uint8_t>(count >> 8);
  req[5] = static_cast<uint8_t>(count & 0xFF);
  const uint16_t crc = modbus_crc16(req, 6);
  req[6] = static_cast<uint8_t>(crc & 0xFF);
  req[7] = static_cast<uint8_t>(crc >> 8);

  const uint8_t byte_count = static_cast<uint8_t>((count + 7) / 8);
  uint8_t resp[5 + 4];
  const size_t expected_len = 5 + byte_count;
  if (!send_and_receive(req, sizeof(req), resp, expected_len)) {
    return "ERR,timeout_or_crc";
  }
  if (resp[0] != slave) {
    return "ERR,slave_mismatch";
  }
  if ((resp[1] & 0x80) != 0) {
    return "ERR,modbus_exc_" + String(resp[2]);
  }
  if (resp[1] != 0x01 || resp[2] != byte_count) {
    return "ERR,malformed_response";
  }

  String out = "OK";
  for (uint16_t i = 0; i < count; ++i) {
    const uint8_t bit = (resp[3 + (i / 8)] >> (i % 8)) & 0x01;
    out += ",";
    out += String(bit);
  }
  return out;
}

String write_single_coil(uint8_t slave, uint16_t addr, uint16_t state) {
  const uint16_t coil_val = (state != 0) ? 0xFF00 : 0x0000;
  uint8_t req[8];
  req[0] = slave;
  req[1] = 0x05;
  req[2] = static_cast<uint8_t>(addr >> 8);
  req[3] = static_cast<uint8_t>(addr & 0xFF);
  req[4] = static_cast<uint8_t>(coil_val >> 8);
  req[5] = static_cast<uint8_t>(coil_val & 0xFF);
  const uint16_t crc = modbus_crc16(req, 6);
  req[6] = static_cast<uint8_t>(crc & 0xFF);
  req[7] = static_cast<uint8_t>(crc >> 8);

  uint8_t resp[8];
  if (!send_and_receive(req, sizeof(req), resp, sizeof(resp))) {
    return "ERR,timeout_or_crc";
  }
  if (resp[0] != slave) {
    return "ERR,slave_mismatch";
  }
  if ((resp[1] & 0x80) != 0) {
    return "ERR,modbus_exc_" + String(resp[2]);
  }
  return "OK";
}

bool split_cmd(const String& cmd, String parts[4], int& count_out) {
  count_out = 0;
  int start = 0;
  const int len = static_cast<int>(cmd.length());
  while (count_out < 4 && start <= len) {
    int comma = cmd.indexOf(',', start);
    if (comma < 0) {
      parts[count_out++] = cmd.substring(start);
      break;
    }
    parts[count_out++] = cmd.substring(start, comma);
    start = comma + 1;
  }
  return count_out == 4;
}

}  // namespace

void modbus_init() {
  if (MODBUS_USE_RS485) {
    pinMode(MODBUS_DE_RE_PIN, OUTPUT);
    digitalWrite(MODBUS_DE_RE_PIN, LOW);
  }
  MODBUS_SERIAL.begin(MODBUS_BAUD);
  drain_rx();
}

String modbus_execute_cmd(const String& cmd) {
  String parts[4];
  int part_count = 0;
  if (!split_cmd(cmd, parts, part_count)) {
    return "ERR,invalid_cmd_format";
  }

  const String& op = parts[0];
  const long slave_l = parts[1].toInt();
  const long arg1_l = parts[2].toInt();
  const long arg2_l = parts[3].toInt();

  if (slave_l <= 0 || slave_l > 247 || arg1_l < 0 || arg2_l < 0) {
    return "ERR,invalid_args";
  }

  const uint8_t slave = static_cast<uint8_t>(slave_l);
  const uint16_t arg1 = static_cast<uint16_t>(arg1_l);
  const uint16_t arg2 = static_cast<uint16_t>(arg2_l);

  if (op == "read_holding") {
    return read_registers(slave, 0x03, arg1, arg2);
  }
  if (op == "read_input") {
    return read_registers(slave, 0x04, arg1, arg2);
  }
  if (op == "write_reg") {
    return write_single_register(slave, arg1, arg2);
  }
  if (op == "read_coils") {
    return read_coils(slave, arg1, arg2);
  }
  if (op == "write_coil") {
    return write_single_coil(slave, arg1, arg2);
  }
  return "ERR,unknown_op";
}

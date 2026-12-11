# UNO Q Modular STM32U585 Firmware (`OLED + Modbus RTU Master`)

Modular STM32U585 Arduino sketch that owns both header peripherals on UNO Q:
- **I2C OLED (SH1106 128x64):** `Wire` (`D20 SDA`, `D21 SCL`, `3.3V`)
- **Modbus RTU Master:** `Serial1` (`D0 RX`, `D1 TX`, `3.3V` logic, optional `D2` `DE/RE` for RS485)

`unoQ_oled_bridge/python/oled_bridge.py` (and its `systemd` service) continues to work unchanged via `Bridge.provide("update_oled", ...)`.

---

## Module Layout

```text
unoQ_stm32_firmware/unoq_stm32_node/
├── unoq_stm32_node.ino   # Clean setup() + loop() orchestrator
├── config.h              # Pinout, baud rate, RS485 DE/RE toggle, timeouts
├── oled_module.h/.cpp    # SH1106 U8g2 rendering
├── modbus_module.h/.cpp  # Zero-dependency Modbus RTU Master (FC01,03,04,05,06)
└── bridge_module.h/.cpp  # Arduino_RouterBridge RPC registration
```

---

## Flash on UNO Q

```bash
cd /home/arduino/unoq_edge_gateway
git pull --ff-only origin develop
arduino-cli compile --fqbn arduino:zephyr:unoq -u \
  /home/arduino/unoq_edge_gateway/unoQ_stm32_firmware/unoq_stm32_node
```

## Quick Modbus Test (from UNO Q Linux Terminal)

```bash
sudo python3 /home/arduino/unoq_edge_gateway/unoQ_stm32_firmware/python/modbus_bridge.py read-holding 1 0 4
sudo python3 /home/arduino/unoq_edge_gateway/unoQ_stm32_firmware/python/modbus_bridge.py write-reg 1 0 123
sudo python3 /home/arduino/unoq_edge_gateway/unoQ_stm32_firmware/python/modbus_bridge.py write-coil 1 0 1
```

# UNO Q 1.3" SH1106 I2C OLED Integration

Displays live UNO Q Edge Gateway status on a 1.3" SH1106 I2C OLED connected to the UNO Q Arduino header (`Wire` on STM32U585):
- **Wi-Fi Status:** `WIFI:UP 192.168.68.129` or `WIFI: DOWN`
- **MQTT Device LWT Status:** `<device_id>` and `STATUS: ONLINE` / `OFFLINE` (cycles across onboarded devices)
- **New Device Onboarding:** Shows `NEW DEVICE ONBOARDED` + `<device_id>` for 10 seconds when a new device authenticates

---

## 1. Wiring (3.3V Logic Only)

| UNO Q Header | 1.3" SH1106 OLED |
|---|---|
| `3.3V` | `VCC` |
| `GND` | `GND` |
| `SDA` (Pin `20`) | `SDA` |
| `SCL` (Pin `21`) | `SCL` |

---

## 2. Flashing the STM32U585 Sketch (One-Time Setup)

Because the header I2C pins (`SDA 20` / `SCL 21`) belong to the **STM32U585** microcontroller, you flash `sketch/unoq_oled_display/unoq_oled_display.ino` **once** onto the STM32U585. After that, all display logic runs in `python/oled_bridge.py` on Linux via `Arduino_RouterBridge`.

### Option A: Using Arduino App Lab (on UNO Q)
1. Create or open an App Lab project on UNO Q.
2. Install the **U8g2** library (`U8g2` by oliver) in App Lab / Library Manager.
3. Copy `unoq_oled_display.ino` into the sketch and `oled_bridge.py` as the Python app entrypoint, then click **Run**.

### Option B: Using `arduino-cli` on UNO Q
```bash
arduino-cli lib install "U8g2"
arduino-cli compile --fqbn arduino:zephyr:unoq /home/arduino/unoq_edge_gateway/unoQ_oled_bridge/sketch/unoq_oled_display
arduino-cli upload  --fqbn arduino:zephyr:unoq /home/arduino/unoq_edge_gateway/unoQ_oled_bridge/sketch/unoq_oled_display
```
Then run the Python bridge on UNO Q:
```bash
sudo python3 /home/arduino/unoq_edge_gateway/unoQ_oled_bridge/python/oled_bridge.py
```

### Auto-Start on Boot (`systemd`)
```bash
bash /home/arduino/unoq_edge_gateway/unoQ_oled_bridge/systemd/install_oled_service.sh
```
Check logs anytime with:
```bash
sudo journalctl -u unoq-oled-bridge.service -f
```

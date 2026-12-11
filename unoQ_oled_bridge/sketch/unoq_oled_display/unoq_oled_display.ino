#include <Arduino.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <Arduino_RouterBridge.h>

// 1.3" SH1106 I2C OLED (128x64) on UNO Q header Wire (SDA=20, SCL=21, VCC=3.3V)
U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, /* reset=*/ U8X8_PIN_NONE);

static String g_lines[4] = {
  "UNO Q EDGE GATEWAY",
  "OLED: SH1106 OK",
  "Waiting for Linux",
  "RouterBridge..."
};
static volatile bool g_dirty = true;

static void parseLines(const String& payload) {
  for (int i = 0; i < 4; ++i) {
    g_lines[i] = "";
  }
  int lineIdx = 0;
  int start = 0;
  while (lineIdx < 4 && start <= static_cast<int>(payload.length())) {
    int nl = payload.indexOf('\n', start);
    if (nl < 0) {
      g_lines[lineIdx] = payload.substring(start);
      break;
    }
    g_lines[lineIdx] = payload.substring(start, nl);
    start = nl + 1;
    lineIdx++;
  }
  g_dirty = true;
}

void updateOled(String payload) {
  parseLines(payload);
}

static void renderOled() {
  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_6x10_tf);  // ~21 chars per line on 128px width
  u8g2.drawStr(0, 12, g_lines[0].c_str());
  u8g2.drawHLine(0, 16, 128);
  u8g2.drawStr(0, 30, g_lines[1].c_str());
  u8g2.drawStr(0, 45, g_lines[2].c_str());
  u8g2.drawStr(0, 60, g_lines[3].c_str());
  u8g2.sendBuffer();
}

void setup() {
  Wire.begin();
  u8g2.begin();
  renderOled();

  Bridge.begin();
  delay(500);
  Bridge.provide("update_oled", updateOled);
}

void loop() {
  if (g_dirty) {
    g_dirty = false;
    renderOled();
  }
  delay(50);
}

#include "oled_module.h"

#include <U8g2lib.h>
#include <Wire.h>

static U8G2_SH1106_128X64_NONAME_F_HW_I2C u8g2(U8G2_R0, /* reset=*/U8X8_PIN_NONE);

static String g_lines[4] = {
  "UNO Q EDGE GATEWAY",
  "STM32: OLED+MODBUS",
  "Waiting for Linux",
  "RouterBridge..."
};
static volatile bool g_dirty = true;

void oled_init() {
  Wire.begin();
  u8g2.begin();
  oled_render_if_dirty();
}

void oled_set_lines(const String& payload) {
  for (int i = 0; i < 4; ++i) {
    g_lines[i] = "";
  }
  int lineIdx = 0;
  int start = 0;
  const int len = static_cast<int>(payload.length());
  while (lineIdx < 4 && start <= len) {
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

void oled_render_if_dirty() {
  if (!g_dirty) {
    return;
  }
  g_dirty = false;

  u8g2.clearBuffer();
  u8g2.setFont(u8g2_font_6x10_tf);  // ~21 chars per line on 128px width
  u8g2.drawStr(0, 12, g_lines[0].c_str());
  u8g2.drawHLine(0, 16, 128);
  u8g2.drawStr(0, 30, g_lines[1].c_str());
  u8g2.drawStr(0, 45, g_lines[2].c_str());
  u8g2.drawStr(0, 60, g_lines[3].c_str());
  u8g2.sendBuffer();
}

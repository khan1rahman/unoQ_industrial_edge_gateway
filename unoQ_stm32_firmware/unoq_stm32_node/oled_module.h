#pragma once

#include <Arduino.h>

void oled_init();
void oled_set_lines(const String& payload);
void oled_render_if_dirty();

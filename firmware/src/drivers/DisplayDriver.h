#pragma once

#include <stdint.h>
#include <GyverOLED.h>
#include "../config.h"

// Инициализация SSD1306, кадровый буфер (NFR-3), примитивы рисования.
// Не решает, какие цифры показывать.
class DisplayDriver {
public:
    bool begin();
    void clear();
    void flush();
    void text(int x, int y, uint8_t scale, const char* str, bool invert = false);
    void rect(int x0, int y0, int x1, int y1);
    void fillRect(int x0, int y0, int x1, int y1);
    void hline(int y, int x0, int x1);
    void circle(int x, int y, int radius, bool filled);

private:
    GyverOLED<SSD1306_128x64, OLED_BUFFER> _oled{OLED_I2C_ADDRESS};
};
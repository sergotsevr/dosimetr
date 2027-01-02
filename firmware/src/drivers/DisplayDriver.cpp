#include "DisplayDriver.h"

#include <Wire.h>

bool DisplayDriver::begin() {
    // GyverOLED::init(sda, scl) сам поднимает Wire на заданных пинах.
    _oled.init(PIN_I2C_SDA, PIN_I2C_SCL);
    _oled.flipH(CFG_OLED_FLIP_H);
    _oled.flipV(CFG_OLED_FLIP_V);
    _oled.setContrast(CFG_OLED_CONTRAST);
    _oled.clear();
    _oled.update();

    Wire.beginTransmission(OLED_I2C_ADDRESS);
    return Wire.endTransmission() == 0;
}

void DisplayDriver::clear() {
    _oled.clear();
}

void DisplayDriver::flush() {
    _oled.update();
}

void DisplayDriver::text(int x, int y, uint8_t scale, const char* str, bool invert) {
    _oled.setScale(scale);
    _oled.setCursorXY(x, y);
    _oled.invertText(invert);
    _oled.print(str);
    _oled.invertText(false);
}

void DisplayDriver::rect(int x0, int y0, int x1, int y1) {
    _oled.rect(x0, y0, x1, y1, OLED_STROKE);
}

void DisplayDriver::fillRect(int x0, int y0, int x1, int y1) {
    _oled.rect(x0, y0, x1, y1, OLED_FILL);
}

void DisplayDriver::hline(int y, int x0, int x1) {
    _oled.fastLineH(y, x0, x1);
}

void DisplayDriver::circle(int x, int y, int radius, bool filled) {
    _oled.circle(x, y, radius, filled ? OLED_FILL : OLED_STROKE);
}
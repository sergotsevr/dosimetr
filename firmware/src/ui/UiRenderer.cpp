#include "UiRenderer.h"

#include <stdio.h>
#include <string.h>
#include "../config.h"

// Раскладка (жёлтая зона 0–15, голубая 16–63):
//   y0..15   ДОЗИМЕТР | НЕ КАЛИБР | индикатор связи
//   y16..31  крупное динамическое значение + мкР/ч
//   y32..39  Дин  xx.x мкР/ч
//   y40..47  Стат xx.x мкР/ч  (до прогрева — полоса прогресса)
//   y48..55  Имп  0012345
//   y56..63  предупреждение / прогрев / калибровка

void UiRenderer::render(DisplayDriver& display, const RadiationState& s) {
    display.clear();

    display.text(0, 1, 1, "ДОЗИМЕТР");
    if (!s.calibrationOk) display.text(52, 1, 1, "НЕ КАЛИБР", true);
    display.circle(121, 5, 4, s.sensorOnline);
    display.hline(15, 0, 127);

    if (!s.sensorOnline) {
        display.text(31, 28, 1, "НЕТ ДАТЧИКА");
        display.flush();
        return;
    }

    char buf[16];

    uint16_t sens = s.sensitivityActive ? s.sensitivityActive : s.sensitivityTarget;
    bool overRange = false;
    if (sens > 0) {
        overRange = s.doseRateDynamic > DOSE_RATE_LIMIT_NUMERATOR / sens;
    }
    int bigWidth;
    if (overRange) {
        strcpy(buf, ">предел");
        bigWidth = 7 * 12;  // strlen считает байты UTF-8, а не ширину глифов
    } else {
        formatDose(s.doseRateDynamic, buf, sizeof(buf));
        bigWidth = static_cast<int>(strlen(buf)) * 12;
    }
    display.text(4, 18, 2, buf);
    display.text(4 + bigWidth + 6, 26, 1, "мкР/ч");

    display.text(0, 32, 1, "Дин");
    formatDose(s.doseRateDynamic, buf, sizeof(buf));
    display.text(30, 32, 1, buf);
    display.text(78, 32, 1, "мкР/ч");

    display.text(0, 40, 1, "Стат");
    if (s.staticValid) {
        formatDose(s.doseRateStatic, buf, sizeof(buf));
        display.text(30, 40, 1, buf);
        display.text(78, 40, 1, "мкР/ч");
    } else {
        // R-2: вместо заниженного значения — прогресс заполнения окна.
        display.rect(30, 40, 90, 47);
        int fill = static_cast<int>(58.0f * s.warmupPct / 100.0f);
        if (fill > 0) display.fillRect(31, 41, 31 + fill, 46);
        snprintf(buf, sizeof(buf), "%u%%", static_cast<unsigned>(s.warmupPct));
        display.text(94, 40, 1, buf);
    }

    display.text(0, 48, 1, "Имп");
    snprintf(buf, sizeof(buf), "%07lu", static_cast<unsigned long>(s.pulsesTotal));
    display.text(30, 48, 1, buf);

    if (!s.calibrationOk) {
        display.text(0, 56, 1, "Показания неточны!");
    } else if (!s.staticValid) {
        display.text(0, 56, 1, "Прогрев статики");
    } else {
        snprintf(buf, sizeof(buf), "Кал %u имп/мкР", s.sensitivityActive);
        display.text(0, 56, 1, buf);
    }

    display.flush();
}

void UiRenderer::formatDose(float value, char* buf, size_t bufSize) {
    if (value < 100.0f) {
        snprintf(buf, bufSize, "%.1f", value);
    } else {
        snprintf(buf, bufSize, "%.0f", value);
    }
}
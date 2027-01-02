#pragma once

#include <stddef.h>
#include "../domain/RadiationState.h"
#include "../drivers/DisplayDriver.h"

// Раскладка 128x64 (раздел 8), форматирование чисел, единицы, индикаторы.
// Не читает датчик.
class UiRenderer {
public:
    void render(DisplayDriver& display, const RadiationState& state);

private:
    static void formatDose(float value, char* buf, size_t bufSize);
};
#pragma once

#include <stddef.h>
#include <stdint.h>

#include "../config.h"
#include "../domain/RadiationState.h"

// Поток телеметрии для хоста: одна строка на измерение
//   DSM1 {"type":"reading",...}\n
// Только читает RadiationState (значения из service.state()), не меняет
// логику измерений/калибровки и не зависит от [diag] (DEBUG_SERIAL).
class Telemetry {
public:
    static constexpr size_t BUFFER_SIZE = 512;

    // Вызывать один раз в setup(). Сам вывод не выполняет.
    void begin();

    // Вызывать в loop() после service.update(nowMs) с тем же nowMs
    // и state = service.state(). Первая строка уходит сразу на первом
    // витке loop() после первого опроса, далее раз в TELEMETRY_PERIOD_MS.
    void update(uint32_t nowMs, const RadiationState& state);

private:
    bool emit(uint32_t nowMs, const RadiationState& state);

    char _buffer[BUFFER_SIZE];
    uint32_t _lastEmitMs = 0;
    uint32_t _seq = 1;
};

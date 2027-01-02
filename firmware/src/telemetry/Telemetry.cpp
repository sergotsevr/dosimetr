#include "Telemetry.h"

#include <Arduino.h>
#include <stdio.h>

namespace {

const char kTrue[] = "true";
const char kFalse[] = "false";

inline const char* jsonBool(bool value) {
    return value ? kTrue : kFalse;
}

}  // namespace

void Telemetry::begin() {
    _seq = 1;
    // Как и у DosimeterService: сдвигаем «прошлую» метку на период назад,
    // чтобы первая строка ушла сразу на первом витке loop() после опроса,
    // а не через TELEMETRY_PERIOD_MS. В setup() вывод не выполняется.
    _lastEmitMs = millis() - TELEMETRY_PERIOD_MS;
}

void Telemetry::update(uint32_t nowMs, const RadiationState& state) {
    if (!TELEMETRY_ENABLED) return;
    if (static_cast<uint32_t>(nowMs - _lastEmitMs) < TELEMETRY_PERIOD_MS) return;
    if (!emit(nowMs, state)) return;  // строка не собралась — повторим на следующем витке
    _lastEmitMs = nowMs;
}

bool Telemetry::emit(uint32_t nowMs, const RadiationState& s) {
    // Все поля — числа или фиксированные строки (true/false), экранирование
    // не требуется. Дозы/импульсы/прогрев — из service.state().
    int len = snprintf(_buffer, sizeof(_buffer),
        "DSM1 {\"type\":\"reading\",\"protocol\":1,\"seq\":%lu,\"uptime_ms\":%lu,"
        "\"sensor_online\":%s,\"calibration_ok\":%s,"
        "\"dose_rate_dynamic_ur_h\":%.2f,\"dose_rate_static_ur_h\":%.2f,"
        "\"pulses_total\":%lu,\"cps\":%.2f,"
        "\"sensitivity_imp_per_ur\":%u,\"sensor_firmware_version\":%u,"
        "\"sensor_uptime_s\":%lu,\"warmup_pct\":%.1f,\"static_valid\":%s}",
        static_cast<unsigned long>(_seq),
        static_cast<unsigned long>(nowMs),
        jsonBool(s.sensorOnline), jsonBool(s.calibrationOk),
        static_cast<double>(s.doseRateDynamic), static_cast<double>(s.doseRateStatic),
        static_cast<unsigned long>(s.pulsesTotal),
        static_cast<double>(s.cps),
        static_cast<unsigned>(s.sensitivityActive),
        static_cast<unsigned>(s.firmwareVersion),
        static_cast<unsigned long>(s.sensorUptimeSec),
        static_cast<double>(s.warmupPct),
        jsonBool(s.staticValid));
    if (len <= 0 || static_cast<size_t>(len) >= sizeof(_buffer)) return false;

    Serial.println(_buffer);  // добавляет перевод строки
    ++_seq;
    return true;
}

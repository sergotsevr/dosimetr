#include "DosimeterService.h"

#include <Arduino.h>

void DosimeterService::begin(RadSensDriver* driver, bool sensorPresent) {
    _driver = driver;
    _startMs = millis();
    // Первый опрос — сразу на первом витке loop(), не через секунду.
    _lastPollMs = _startMs - SENSOR_POLL_PERIOD_MS;
    _lastDiagMs = _startMs;
    _state.sensorOnline = sensorPresent;
    _state.sensitivityTarget = RAD_SENSITIVITY_IMP_PER_UR;
    _state.firmwareVersion = sensorPresent ? driver->firmwareVersion() : 0;
}

void DosimeterService::setCalibration(CalibrationStatus status, uint16_t active, uint16_t target) {
    _state.calibrationOk = (status == CalibrationStatus::Ok);
    _state.sensitivityActive = active;
    _state.sensitivityTarget = target;
}

void DosimeterService::setSensorFirmwareVersion(uint8_t version) {
    _state.firmwareVersion = version;
}

void DosimeterService::update(uint32_t nowMs) {
    if (!_driver) return;
    if (nowMs - _lastPollMs >= SENSOR_POLL_PERIOD_MS) {
        _lastPollMs = nowMs;
        poll(nowMs);
    }
    if (nowMs - _lastDiagMs >= DIAG_PERIOD_MS) {
        _lastDiagMs = nowMs;
        diagnostics();
    }
}

void DosimeterService::poll(uint32_t nowMs) {
    float dyn = 0.0f;
    float stat = 0.0f;
    uint32_t pulses = 0;

    if (_driver->read(dyn, stat, pulses)) {
        if (!_state.sensorOnline) {
            // Связь восстановилась (FR-7): разрыв не должен дать ложный CPS.
            _havePrevPulses = false;
        }
        _state.sensorOnline = true;
        _state.doseRateDynamic = dyn;
        _state.doseRateStatic = stat;
        _state.pulsesTotal = pulses;
        if (_havePrevPulses) {
            uint32_t delta = pulses - _prevPulses;
            _state.pulsesLastPeriod = (delta > 65535) ? 65535 : static_cast<uint16_t>(delta);
            _state.cps = static_cast<float>(delta) * 1000.0f / static_cast<float>(SENSOR_POLL_PERIOD_MS);
        }
        _prevPulses = pulses;
        _havePrevPulses = true;
    } else {
        // Обрыв: последние валидные значения остаются в _state,
        // UI не показывает «0 мкР/ч» как измерение (R-3).
        _state.sensorOnline = false;
        _state.cps = 0.0f;
        _state.pulsesLastPeriod = 0;
    }

    _state.sensorUptimeSec = (nowMs - _startMs) / 1000;
    uint32_t pct = _state.sensorUptimeSec * 100 / STATIC_WINDOW_SEC;
    _state.warmupPct = (pct > 100) ? 100.0f : static_cast<float>(pct);
    _state.staticValid = _state.sensorUptimeSec >= STATIC_WINDOW_SEC;
}

void DosimeterService::diagnostics() {
    if (!DEBUG_SERIAL) return;
    Serial.print(F("[diag] online="));
    Serial.print(_state.sensorOnline ? 1 : 0);
    Serial.print(F(" fw="));
    Serial.print(_state.firmwareVersion);
    Serial.print(F(" sens="));
    Serial.print(_state.sensitivityActive);
    Serial.print('/');
    Serial.print(_state.sensitivityTarget);
    Serial.print(F(" calOk="));
    Serial.print(_state.calibrationOk ? 1 : 0);
    Serial.print(F(" dyn="));
    Serial.print(_state.doseRateDynamic, 1);
    Serial.print(F(" stat="));
    Serial.print(_state.doseRateStatic, 1);
    Serial.print(F(" uR/h pulses="));
    Serial.print(_state.pulsesTotal);
    Serial.print(F(" cps="));
    Serial.print(_state.cps, 2);
    Serial.print(F(" up="));
    Serial.print(_state.sensorUptimeSec);
    Serial.print(F("s warmup="));
    Serial.print(_state.warmupPct, 0);
    Serial.println('%');
}

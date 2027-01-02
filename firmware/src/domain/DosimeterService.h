#pragma once

#include <stdint.h>
#include "../config.h"
#include "RadiationState.h"
#include "../drivers/RadSensDriver.h"

// Периодический опрос по таймеру, накопление импульсов, состояние
// прогрева статического окна, статус связи и калибровки.
// Не знает про пиксели и про I2C API.
class DosimeterService {
public:
    void begin(RadSensDriver* driver, bool sensorPresent);
    void setCalibration(CalibrationStatus status, uint16_t active, uint16_t target);
    void setSensorFirmwareVersion(uint8_t version);
    void update(uint32_t nowMs);
    const RadiationState& state() const { return _state; }

private:
    void poll(uint32_t nowMs);
    void diagnostics();

    RadSensDriver* _driver = nullptr;
    RadiationState _state{};
    uint32_t _lastPollMs = 0;
    uint32_t _lastDiagMs = 0;
    uint32_t _startMs = 0;
    uint32_t _prevPulses = 0;
    bool _havePrevPulses = false;
};

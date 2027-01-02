#pragma once

#include <stdint.h>
#include <CG_RadSens.h>
#include "../config.h"

enum class CalibrationStatus : uint8_t {
    NotRun,
    Ok,
    ReadFailed,
    WriteFailed,
    Mismatch,
};

// Обёртка над CG_RadSens: инициализация, проверка ID, различение
// «ошибка чтения» и «ноль» (R-3), калибровка чувствительности (FR-5).
// Не форматирует строки и не рисует.
class RadSensDriver {
public:
    explicit RadSensDriver(uint8_t address = RADSENS_I2C_ADDRESS);

    bool begin();
    bool ping();
    bool read(float& doseDynamic, float& doseStatic, uint32_t& pulsesTotal);
    CalibrationStatus ensureCalibration(uint16_t target);

    uint8_t chipId() const { return _chipId; }
    uint8_t firmwareVersion() const { return _fwVer; }
    uint16_t sensitivityActive() const { return _sensitivity; }
    bool online() const { return _online; }

private:
    CG_RadSens _rs;
    uint8_t _address;
    uint8_t _chipId = 0;
    uint8_t _fwVer = 0;
    uint16_t _sensitivity = 0;
    bool _online = false;
};
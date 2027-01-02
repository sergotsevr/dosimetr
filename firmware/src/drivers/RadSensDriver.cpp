#include "RadSensDriver.h"

#include <Wire.h>

RadSensDriver::RadSensDriver(uint8_t address) : _rs(address), _address(address) {}

bool RadSensDriver::begin() {
    _online = false;
    if (!_rs.init()) return false;
    _chipId = _rs.getChipId();
    if (_chipId != RADSENS_CHIP_ID) return false;
    _fwVer = _rs.getFirmwareVersion();
    _online = true;
    return true;
}

bool RadSensDriver::ping() {
    Wire.beginTransmission(_address);
    return Wire.endTransmission() == 0;
}

bool RadSensDriver::read(float& doseDynamic, float& doseStatic, uint32_t& pulsesTotal) {
    // Библиотека возвращает 0 и при ошибке, и при реальном нуле (R-3),
    // поэтому валидность транзакции проверяется пингом до и после чтения.
    if (!ping()) {
        _online = false;
        return false;
    }
    float dyn = _rs.getRadIntensyDynamic();
    float stat = _rs.getRadIntensyStatic();
    uint32_t pulses = _rs.getNumberOfPulses();
    if (!ping()) {
        _online = false;
        return false;
    }
    doseDynamic = dyn;
    doseStatic = stat;
    pulsesTotal = pulses;
    _online = true;
    return true;
}

CalibrationStatus RadSensDriver::ensureCalibration(uint16_t target) {
    uint16_t current = _rs.getSensitivity();
    if (current == 0) return CalibrationStatus::ReadFailed;

    // NFR-5: регистр энергонезависимый — пишем только при реальном расхождении.
    if (current != target) {
        if (!_rs.setSensitivity(target)) return CalibrationStatus::WriteFailed;
        current = _rs.getSensitivity();
        _sensitivity = current;
        return (current == target) ? CalibrationStatus::Ok : CalibrationStatus::Mismatch;
    }
    _sensitivity = current;
    return CalibrationStatus::Ok;
}
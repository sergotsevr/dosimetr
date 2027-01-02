#pragma once

#include <stdint.h>

// Контракт между слоями (раздел 6.3 документа).
// Заполняет DosimeterService, читает UiRenderer.
struct RadiationState {
    float doseRateDynamic = 0.0f;     // мкР/ч, динамическое окно
    float doseRateStatic = 0.0f;      // мкР/ч, статическое окно
    uint32_t pulsesTotal = 0;         // импульсов с момента включения
    uint16_t pulsesLastPeriod = 0;    // импульсов за последний период опроса
    float cps = 0.0f;                 // импульсов в секунду (расчётное)
    uint8_t firmwareVersion = 0;      // версия прошивки платы
    uint16_t sensitivityActive = 0;   // фактически установленная в 0x12, имп/мкР
    uint16_t sensitivityTarget = 0;   // заданная в config.h, имп/мкР
    bool calibrationOk = false;       // запись подтверждена перечитыванием
    bool sensorOnline = false;        // связь есть
    uint32_t sensorUptimeSec = 0;     // сколько секунд идёт измерение
    float warmupPct = 0.0f;           // 0..100, заполнение статического окна
    bool staticValid = false;         // статическое значение достоверно
};
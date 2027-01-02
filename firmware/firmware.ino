// Дозиметр: RadSensor + СБМ-20, ESP32-WROOM-32, OLED SSD1306 128x64.
// Этап 1 (MVP): локальный дисплей, мощность дозы и счёт импульсов.
// Архитектура: docs/01-requirements-architecture.md, раздел 6.

#include <Wire.h>
#include "src/config.h"
#include "src/drivers/RadSensDriver.h"
#include "src/drivers/DisplayDriver.h"
#include "src/domain/DosimeterService.h"
#include "src/ui/UiRenderer.h"
#include "src/telemetry/Telemetry.h"
#include "src/ota/OtaService.h"

static RadSensDriver sensor(RADSENS_I2C_ADDRESS);
static DisplayDriver display;
static DosimeterService service;
static UiRenderer ui;
static Telemetry telemetry;
static OtaService ota;

static uint32_t lastRenderMs = 0;
static uint32_t lastSensorRecoveryMs = 0;
static uint32_t sensorRecoveryPeriodMs = SENSOR_RECOVERY_PERIOD_MS;

// RadSens может не успеть ответить сразу после подачи питания (в том числе
// после переподключения USB). Повторяем инициализацию и калибровку, пока она
// не подтвердится; при серии ошибок калибровки увеличиваем паузу, чтобы не
// дёргать энергонезависимый регистр слишком часто. Если датчика нет на шине,
// период остаётся небольшим и попытка повторится быстро после его появления.
static void tryRecoverSensor() {
    if (!sensor.begin()) {
        sensorRecoveryPeriodMs = SENSOR_RECOVERY_PERIOD_MS;
        return;
    }

    CalibrationStatus cal = sensor.ensureCalibration(RAD_SENSITIVITY_IMP_PER_UR);
    service.setCalibration(cal, sensor.sensitivityActive(), RAD_SENSITIVITY_IMP_PER_UR);
    service.setSensorFirmwareVersion(sensor.firmwareVersion());

    if (cal == CalibrationStatus::Ok) {
        sensorRecoveryPeriodMs = SENSOR_RECOVERY_PERIOD_MS;
        if (DEBUG_SERIAL) {
            Serial.print(F("[recover] calibration ok sens="));
            Serial.println(sensor.sensitivityActive());
        }
    } else {
        const uint32_t doubled = sensorRecoveryPeriodMs * 2;
        sensorRecoveryPeriodMs = (doubled > SENSOR_RECOVERY_MAX_PERIOD_MS) ? SENSOR_RECOVERY_MAX_PERIOD_MS : doubled;
    }
}

void setup() {
    if (DEBUG_SERIAL || TELEMETRY_ENABLED) Serial.begin(SERIAL_BAUD);

    bool displayOk = display.begin();  // поднимает Wire на пинах из config.h
    Wire.setClock(I2C_FREQUENCY_HZ);

    bool sensorOk = sensor.begin();
    service.begin(&sensor, sensorOk);
    telemetry.begin();  // только инициализация: первая строка уйдёт в loop() после опроса

    // Первая попытка калибровки — в setup() (раздел 6.4). Если RadSens ещё не
    // готов или запись не подтвердилась, loop() повторит её с паузой (см.
    // tryRecoverSensor): после переподключения USB датчику нужно время на старт.
    CalibrationStatus cal = CalibrationStatus::NotRun;
    if (sensorOk) {
        cal = sensor.ensureCalibration(RAD_SENSITIVITY_IMP_PER_UR);
        service.setCalibration(cal, sensor.sensitivityActive(), RAD_SENSITIVITY_IMP_PER_UR);
    }
    // Первая повторная попытка — на первом витке loop(); если RadSens не был
    // готов в setup(), это даст ему шанс сразу после инициализации дисплея/шины.
    lastSensorRecoveryMs = millis() - SENSOR_RECOVERY_PERIOD_MS;
    sensorRecoveryPeriodMs = SENSOR_RECOVERY_PERIOD_MS;

    if (DEBUG_SERIAL) {
        Serial.print(F("[init] display="));
        Serial.print(displayOk ? F("ok") : F("NOT FOUND"));
        Serial.print(F(" sensor="));
        Serial.print(sensorOk ? F("ok") : F("NOT FOUND"));
        Serial.print(F(" chipId=0x"));
        Serial.print(sensor.chipId(), HEX);
        Serial.print(F(" fw="));
        Serial.print(sensor.firmwareVersion());
        Serial.print(F(" calibration="));
        Serial.println(static_cast<int>(cal));
    }

    ui.render(display, service.state());
    ota.begin(&service);
}

void loop() {
    uint32_t now = millis();
    service.update(now);

    // После переподключения USB плата стартует заново, и RadSens может быть
    // ещё не готов. Пока калибровка не подтверждена, периодически повторяем
    // инициализацию/калибровку — OLED и телеметрия обновятся автоматически.
    if (!service.state().calibrationOk && (now - lastSensorRecoveryMs) >= sensorRecoveryPeriodMs) {
        lastSensorRecoveryMs = now;
        tryRecoverSensor();
    }

    ota.update(now);
    telemetry.update(now, service.state());
    if (now - lastRenderMs >= UI_RENDER_PERIOD_MS) {
        lastRenderMs = now;
        ui.render(display, service.state());
    }
}

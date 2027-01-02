#pragma once

#include <stdint.h>

// ---------------- Пины (ESP32-WROOM-32 DevKit V1) ----------------
constexpr int PIN_I2C_SDA = 21;
constexpr int PIN_I2C_SCL = 22;
constexpr uint32_t I2C_FREQUENCY_HZ = 100000;  // R-F: этап 1 — 100 кГц

// ---------------- Адреса I2C ----------------
constexpr uint8_t RADSENS_I2C_ADDRESS = 0x66;
constexpr uint8_t RADSENS_CHIP_ID = 0x7D;
constexpr uint8_t OLED_I2C_ADDRESS = 0x3C;

// ---------------- Калибровка (раздел 5 документа) ----------------
// СБМ-20: 60–75 имп/мкР, разброс до ±20% между экземплярами.
// 67 — середина диапазона (O-3). Если есть паспортное значение
// конкретной трубки — заменить на него.
constexpr uint16_t RAD_SENSITIVITY_IMP_PER_UR = 67;

// ---------------- Периоды планировщика (раздел 6.4) ----------------
constexpr uint32_t SENSOR_POLL_PERIOD_MS = 1000;  // NFR-2 / R-1: строго 1 Гц
constexpr uint32_t UI_RENDER_PERIOD_MS = 500;
constexpr uint32_t DIAG_PERIOD_MS = 5000;

// ---------------- Восстановление связи с RadSens ----------------
// Если при старте (например, сразу после подачи питания по USB) RadSens не
// успел ответить, прошивка повторяет begin() + ensureCalibration(), пока
// калибровка не подтвердится. После успеха повторы прекращаются.
constexpr uint32_t SENSOR_RECOVERY_PERIOD_MS = 2000;
constexpr uint32_t SENSOR_RECOVERY_MAX_PERIOD_MS = 30000;

// Статическое окно платы: T = 500 с (даташит, регистр 0x06)
constexpr uint32_t STATIC_WINDOW_SEC = 500;

// Верхняя граница мощности дозы, оценочная (раздел 5.4):
// 15 120 000 / Pср мкР/ч. Пересчитывается от фактической чувствительности.
constexpr float DOSE_RATE_LIMIT_NUMERATOR = 15120000.0f;

// ---------------- Экран ----------------
// Ориентация — параметр конфигурации (раздел 8.4), а не зашитая константа.
constexpr bool CFG_OLED_FLIP_H = false;
constexpr bool CFG_OLED_FLIP_V = false;
constexpr uint8_t CFG_OLED_CONTRAST = 128;

// ---------------- Отладка ----------------
constexpr bool DEBUG_SERIAL = true;
constexpr uint32_t SERIAL_BAUD = 115200;

// ---------------- Телеметрия для хоста (USB Serial) ----------------
// Поток строк "DSM1 {...}" (одна строка на измерение) раз в TELEMETRY_PERIOD_MS.
// Не зависит от DEBUG_SERIAL: Serial поднимается, если включено хотя бы одно.
constexpr bool TELEMETRY_ENABLED = true;
constexpr uint32_t TELEMETRY_PERIOD_MS = 1000;

// ---------------- Wi-Fi OTA (обновление прошивки без BOOT) ----------------
// ESP32 создаёт собственную точку доступа. Через браузер на телефоне/ПК можно
// загрузить новый firmware.ino.bin. Первая загрузка OTA-прошивки выполняется
// по USB (нужен BOOT), дальше обновления идут по Wi-Fi без кнопки.
constexpr bool OTA_ENABLED = true;
constexpr char OTA_AP_SSID[] = "Dosimeter-OTA";
constexpr char OTA_AP_PASSWORD[] = "dosimeter-ota";  // WPA2, не короче 8 символов
constexpr char OTA_UPLOAD_USER[] = "admin";
constexpr char OTA_UPLOAD_PASSWORD[] = "dosimeter-ota";
// Точка доступа активна столько времени после старта, пока к ней никто не
// подключён. Пока клиент подключён, она не отключается. 0 — не отключать.
constexpr uint32_t OTA_ACTIVE_WINDOW_MS = 15UL * 60UL * 1000UL;

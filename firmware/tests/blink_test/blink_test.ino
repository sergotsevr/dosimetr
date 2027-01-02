// Тестовый скетч: мигание светодиодом на ESP32 (ESP32-WROOM-32 DevKit V1).
//
// Назначение — проверка цепочки «Arduino IDE → плата → LED» до сборки дозиметра.
// Никаких библиотек не требует: только toolchain esp32 (esp32 by Espressif).
//
// Настройка Arduino IDE:
//   Инструменты → Плата: "ESP32 Dev Module"
//   Инструменты → Порт:   COMx (появляется после установки драйвера CP2102/CH340)
//   Скорость монитора порта: 115200
//
// Если плата не прошивается и «залипает» — держать кнопку BOOT при старте загрузки.

// ---------------- Параметры теста ----------------

// Встроенный светодиод DevKit V1 подключён к GPIO2.
// Для внешнего светодиода: анод → GPIO5 (или любой свободный вывод)
// через резистор 220–330 Ом, катод → GND.
constexpr int PIN_LED = 2;

// Период мигания, мс: 500 → 1 Гц (0,5 с горит, 0,5 с погашен).
// Для «медленного» теста поставить 1000 → 0,5 Гц.
constexpr uint32_t BLINK_PERIOD_MS = 500;

// true — писать в Serial каждое переключение (удобно в мониторе порта).
constexpr bool DEBUG_SERIAL = true;
constexpr uint32_t SERIAL_BAUD = 115200;

// ---------------- Состояние ----------------

static bool ledOn = false;
static uint32_t lastToggleMs = 0;
static uint32_t blinkCount = 0;

void setup() {
    pinMode(PIN_LED, OUTPUT);
    digitalWrite(PIN_LED, LOW);  // стартуем с погашенного светодиода

    if (DEBUG_SERIAL) {
        Serial.begin(SERIAL_BAUD);
        delay(200);  // дать USB-мосту подняться, иначе первые строки теряются
        Serial.println();
        Serial.println(F("=== blink_test: ESP32 LED test ==="));
        Serial.print(F("LED pin: GPIO"));
        Serial.println(PIN_LED);
        Serial.print(F("Period: "));
        Serial.print(BLINK_PERIOD_MS);
        Serial.println(F(" ms"));
    }
}

void loop() {
    // Неблокирующее мигание: millis() вместо delay(), чтобы в будущем
    // в этот же цикл можно было добавить опрос датчика.
    const uint32_t now = millis();
    if (now - lastToggleMs < BLINK_PERIOD_MS) return;
    lastToggleMs = now;

    ledOn = !ledOn;
    digitalWrite(PIN_LED, ledOn ? HIGH : LOW);

    if (ledOn) blinkCount++;  // считаем полные циклы «включение»

    if (DEBUG_SERIAL) {
        Serial.print(F("[blink] #"));
        Serial.print(blinkCount);
        Serial.print(F(" led="));
        Serial.println(ledOn ? F("ON") : F("OFF"));
    }
}

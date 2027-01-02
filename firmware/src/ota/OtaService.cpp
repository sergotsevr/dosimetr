#include "OtaService.h"

#include <Arduino.h>
#include <Update.h>
#include <WiFi.h>
#include <stdio.h>

static_assert(sizeof(OTA_AP_PASSWORD) >= 9, "OTA_AP_PASSWORD должен быть не короче 8 символов (WPA2)");
static_assert(sizeof(OTA_UPLOAD_USER) >= 2, "OTA_UPLOAD_USER не должен быть пустым");
static_assert(sizeof(OTA_UPLOAD_PASSWORD) >= 2, "OTA_UPLOAD_PASSWORD не должен быть пустым");

namespace {

const char PAGE_HEAD[] PROGMEM = R"HTML(<!doctype html>
<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Дозиметр · Wi-Fi OTA</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#080e18;color:#e8eef8;font-family:"Segoe UI",Arial,sans-serif;line-height:1.45}
.wrap{max-width:720px;margin:0 auto;padding:26px 18px 38px}.top{display:flex;align-items:center;gap:12px}
.dot{width:12px;height:12px;border-radius:50%;background:#34d399;box-shadow:0 0 0 4px rgba(52,211,153,.15);flex:none}
h1{font-size:28px;margin:0}h1 small{font-size:12px;font-weight:700;color:#fbbf24;letter-spacing:.08em;vertical-align:middle;margin-left:8px}
.sub{color:#9aaec8;margin:8px 0 18px;font-size:13px}.sub b{color:#f4f7fb}
.card{background:#111a2c;border:1px solid #22324a;border-radius:14px;padding:20px;margin:14px 0}
.label{font-size:11px;letter-spacing:.08em;color:#9aaec8;font-weight:700}.value{font-size:50px;font-weight:800;color:#fde68a;line-height:1.1;margin:8px 0 12px}
.value span{font-size:17px;color:#9aaec8;font-weight:600;margin-left:6px}
.row{display:flex;justify-content:space-between;gap:12px;border-top:1px solid #1c2a40;padding:7px 0;font-size:13px}.row span{color:#9aaec8}.row b{font-weight:600;text-align:right}
h2{font-size:18px;margin:0 0 8px}p{margin:8px 0;font-size:14px}code{background:#18243a;padding:2px 6px;border-radius:5px;color:#bfdbfe;font-family:Consolas,monospace}
form{display:flex;flex-wrap:wrap;gap:10px;margin-top:14px}input[type=file]{flex:1;min-width:220px;color:#e8eef8;background:#18243a;border:1px solid #2a3d58;border-radius:8px;padding:9px}
button{background:#fbbf24;color:#131b2b;border:0;border-radius:8px;padding:11px 18px;font-weight:700;cursor:pointer}button:disabled{opacity:.55;cursor:default}
.note{color:#667c99;font-size:12px}a{color:#93c5fd}
footer{color:#667c99;font-size:12px;margin-top:18px;display:flex;justify-content:space-between;gap:10px;flex-wrap:wrap}
.center{max-width:760px;margin:0 auto;padding:40px 20px}.message{font-size:28px;font-weight:700;margin:0 0 12px}.ok{color:#6ee7b7}.bad{color:#fda4af}
</style></head><body><div class="wrap">
)HTML";

const char PAGE_TAIL[] PROGMEM = R"HTML(<footer><span>DosimeterHost · OTA</span><span>Сборка: )HTML" __DATE__ " " __TIME__ R"HTML(</span></footer>
</div><script>
document.getElementById('ota-form').addEventListener('submit',function(){
  var b=document.getElementById('ota-btn'); b.disabled=true; b.textContent='Загрузка…';
});
</script></body></html>
)HTML";

const char SUCCESS_PAGE[] PROGMEM = R"HTML(<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Прошивка обновлена</title><style>body{margin:0;background:#080e18;color:#e8eef8;font-family:"Segoe UI",Arial,sans-serif}.center{max-width:700px;margin:0 auto;padding:40px 20px}.message{font-size:30px;font-weight:700;margin:0 0 12px}.ok{color:#6ee7b7}p{font-size:15px;color:#c8d5e6;line-height:1.5}a{color:#93c5fd}</style></head><body><div class="center"><div class="message ok">Прошивка обновлена</div><p>Плата перезагружается. Точка доступа <b>Dosimeter-OTA</b> снова появится через несколько секунд.</p><p>Подключитесь к ней и откройте <a href="http://192.168.4.1/">http://192.168.4.1/</a>, чтобы проверить статус дозиметра.</p></div></body></html>)HTML";

const char ERROR_HEAD[] PROGMEM = R"HTML(<!doctype html><html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Ошибка обновления</title><style>body{margin:0;background:#080e18;color:#e8eef8;font-family:"Segoe UI",Arial,sans-serif}.center{max-width:700px;margin:0 auto;padding:40px 20px}.message{font-size:28px;font-weight:700;margin:0 0 12px}.bad{color:#fda4af}p{font-size:15px;color:#c8d5e6;line-height:1.5}a{color:#93c5fd}</style></head><body><div class="center"><div class="message bad">Прошивка не обновлена</div><p>)HTML";

const char ERROR_TAIL[] PROGMEM = R"HTML(</p><p><a href="/">← Вернуться на страницу OTA</a></p></div></body></html>)HTML";

String doseText(float value) {
    char buf[16];
    if (value < 100.0f) {
        snprintf(buf, sizeof(buf), "%.1f", value);
    } else {
        snprintf(buf, sizeof(buf), "%.0f", value);
    }
    String text(buf);
    text.replace('.', ',');
    return text;
}

}  // namespace

void OtaService::begin(DosimeterService* service) {
    _service = service;
    if (!OTA_ENABLED) return;

    WiFi.mode(WIFI_AP);
    WiFi.persistent(false);
    if (!WiFi.softAP(OTA_AP_SSID, OTA_AP_PASSWORD)) {
        if (DEBUG_SERIAL) Serial.println(F("[ota] не удалось запустить точку доступа"));
        return;
    }
    delay(100);

    _server.on("/", HTTP_GET, [this]() { handleRoot(); });
    _server.on("/update", HTTP_POST, [this]() { handleUpdateComplete(); }, [this]() { handleUpload(); });
    _server.onNotFound([this]() {
        _server.send(404, "text/plain; charset=utf-8", "Not found");
    });
    _server.begin();
    _active = true;
    _startMs = millis();

    if (DEBUG_SERIAL) {
        Serial.print(F("[ota] AP=\""));
        Serial.print(OTA_AP_SSID);
        Serial.print(F("\" url=http://"));
        Serial.print(WiFi.softAPIP());
        Serial.print(F("/ user="));
        Serial.println(OTA_UPLOAD_USER);
    }
}

void OtaService::update(uint32_t nowMs) {
    if (!_active) return;
    _server.handleClient();

    if (_uploadInProgress) return;
    if (OTA_ACTIVE_WINDOW_MS > 0 && (nowMs - _startMs) >= OTA_ACTIVE_WINDOW_MS && WiFi.softAPgetStationNum() == 0) {
        stopAccessPoint();
    }
}

void OtaService::stopAccessPoint() {
    _server.stop();
    WiFi.softAPdisconnect(true);
    WiFi.mode(WIFI_OFF);
    _active = false;
    if (DEBUG_SERIAL) Serial.println(F("[ota] точка доступа отключена по таймауту"));
}

void OtaService::handleRoot() {
    if (!_server.authenticate(OTA_UPLOAD_USER, OTA_UPLOAD_PASSWORD)) {
        _server.requestAuthentication(BASIC_AUTH, "Dosimeter OTA");
        return;
    }
    _server.sendHeader("Cache-Control", "no-store");
    _server.send(200, "text/html; charset=utf-8", buildPage());
}

void OtaService::handleUpload() {
    HTTPUpload& upload = _server.upload();

    if (upload.status == UPLOAD_FILE_START) {
        _authorized = _server.authenticate(OTA_UPLOAD_USER, OTA_UPLOAD_PASSWORD);
        _uploadStarted = false;
        _uploadOk = false;
        _uploadInProgress = false;
        _uploadError = nullptr;
        if (!_authorized) return;

        String filename = upload.filename;
        filename.toLowerCase();
        if (!filename.endsWith(".bin")) {
            _uploadError = "Выберите файл прошивки с расширением .bin.";
            return;
        }
        if (DEBUG_SERIAL) {
            Serial.print(F("[ota] начало загрузки: "));
            Serial.println(upload.filename);
        }
        if (!Update.begin(UPDATE_SIZE_UNKNOWN)) {
            Update.printError(Serial);
            _uploadError = "Не удалось начать обновление. Проверьте, что плата прошита с OTA-разделом (Minimal SPIFFS / min_spiffs).";
            return;
        }
        _uploadStarted = true;
        _uploadInProgress = true;
    } else if (upload.status == UPLOAD_FILE_WRITE) {
        if (!_uploadStarted) return;
        if (Update.write(upload.buf, upload.currentSize) != upload.currentSize) {
            Update.printError(Serial);
            _uploadError = "Ошибка записи прошивки. Обновление прервано.";
            Update.abort();
            _uploadStarted = false;
            _uploadInProgress = false;
        }
    } else if (upload.status == UPLOAD_FILE_END) {
        if (!_uploadStarted) return;
        _uploadOk = Update.end(true);
        _uploadStarted = false;
        _uploadInProgress = false;
        if (!_uploadOk) {
            Update.printError(Serial);
            _uploadError = "Прошивка не принята. Убедитесь, что это app-образ .bin для ESP32 и он собран с OTA-разделом.";
        }
    } else if (upload.status == UPLOAD_FILE_ABORTED) {
        if (_uploadStarted) Update.abort();
        _uploadStarted = false;
        _uploadInProgress = false;
        _uploadOk = false;
        _uploadError = "Загрузка прервана.";
    }
}

void OtaService::handleUpdateComplete() {
    if (!_authorized) {
        _server.requestAuthentication(BASIC_AUTH, "Dosimeter OTA");
        return;
    }
    _server.sendHeader("Connection", "close");
    _server.sendHeader("Cache-Control", "no-store");
    if (_uploadOk && !Update.hasError()) {
        _server.send(200, "text/html; charset=utf-8", FPSTR(SUCCESS_PAGE));
        if (DEBUG_SERIAL) Serial.println(F("[ota] прошивка обновлена, перезагрузка"));
        delay(800);
        ESP.restart();
        return;
    }

    String page;
    page.reserve(1400);
    page += FPSTR(ERROR_HEAD);
    page += _uploadError ? _uploadError : "Неизвестная ошибка обновления.";
    page += FPSTR(ERROR_TAIL);
    _server.send(500, "text/html; charset=utf-8", page);
}

String OtaService::buildPage() const {
    const RadiationState& s = _service->state();
    String page;
    page.reserve(7000);
    page += FPSTR(PAGE_HEAD);
    page += F("<div class=\"top\"><span class=\"dot\"></span><h1>Дозиметр <small>WI-FI OTA</small></h1></div>");
    page += F("<p class=\"sub\">Точка доступа <b>");
    page += OTA_AP_SSID;
    page += F("</b> · адрес <b>http://");
    page += WiFi.softAPIP().toString();
    page += F("/</b> · обновления без BOOT</p>");

    page += F("<section class=\"card\"><div class=\"label\">МОЩНОСТЬ ДОЗЫ · ДИНАМИЧЕСКАЯ</div><div class=\"value\">");
    page += doseText(s.doseRateDynamic);
    page += F("<span>мкР/ч</span></div>");
    page += F("<div class=\"row\"><span>Датчик RadSens</span><b>");
    page += s.sensorOnline ? "на связи" : "нет связи";
    page += F("</b></div><div class=\"row\"><span>Калибровка</span><b>");
    page += s.calibrationOk ? "подтверждена" : "не подтверждена";
    page += F("</b></div><div class=\"row\"><span>Статическое окно</span><b>");
    if (s.staticValid) {
        page += F("среднее ");
        page += doseText(s.doseRateStatic);
        page += F(" мкР/ч");
    } else {
        page += F("прогрев ");
        page += String(s.warmupPct, 0);
        page += F(" %");
    }
    page += F("</b></div><div class=\"row\"><span>Импульсов / скорость</span><b>");
    page += String(static_cast<unsigned long>(s.pulsesTotal));
    page += F(" / ");
    page += String(s.cps, 2);
    page += F(" имп/с</b></div>");
    page += F("<p class=\"note\">Страница показывает состояние на момент загрузки. Точка доступа активна ");
    if (OTA_ACTIVE_WINDOW_MS > 0) {
        page += String(OTA_ACTIVE_WINDOW_MS / 60000UL);
        page += F(" мин после старта, пока к ней подключён клиент. Для нового сеанса OTA перезагрузите плату (EN или передёрните USB) — BOOT не нужен.</p></section>");
    } else {
        page += F("постоянно, пока плата включена.</p></section>");
    }

    page += F("<section class=\"card\"><h2>Обновление прошивки</h2>");
    page += F("<p>Выберите файл <code>firmware.ino.bin</code>, собранный для ESP32 с OTA-разделом (Arduino IDE: <b>Minimal SPIFFS (1.9MB APP with OTA/128KB SPIFFS)</b>). Не загружайте merged-образ целиком.</p>");
    page += F("<form id=\"ota-form\" method=\"POST\" action=\"/update\" enctype=\"multipart/form-data\">");
    page += F("<input id=\"file\" type=\"file\" name=\"firmware\" accept=\".bin\" required>");
    page += F("<button id=\"ota-btn\" type=\"submit\">Обновить прошивку</button></form>");
    page += F("<p class=\"note\">После успешной загрузки плата перезагрузится. Не отключайте питание. Логин и пароль OTA запрашиваются браузером.</p></section>");
    page += FPSTR(PAGE_TAIL);
    return page;
}

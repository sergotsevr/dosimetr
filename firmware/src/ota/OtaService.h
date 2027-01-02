#pragma once

#include <Arduino.h>
#include <WebServer.h>

#include "../config.h"
#include "../domain/DosimeterService.h"

// Wi-Fi OTA без кнопки BOOT: ESP32 поднимает собственную точку доступа,
// отдаёт страницу со статусом и принимает новый .bin через Update.h.
class OtaService {
public:
    void begin(DosimeterService* service);
    void update(uint32_t nowMs);
    bool active() const { return _active; }

private:
    void handleRoot();
    void handleUpload();
    void handleUpdateComplete();
    void stopAccessPoint();
    String buildPage() const;

    DosimeterService* _service = nullptr;
    WebServer _server{80};
    bool _active = false;
    bool _authorized = false;
    bool _uploadStarted = false;
    bool _uploadOk = false;
    bool _uploadInProgress = false;
    const char* _uploadError = nullptr;
    uint32_t _startMs = 0;
};


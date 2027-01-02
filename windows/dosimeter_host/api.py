"""Локальный HTTP API (только чтение) поверх состояния монитора.

Стандартная библиотека вместо веб-фреймворка: меньше зависимостей у EXE,
а для двух GET-эндпоинтов возможностей http.server достаточно.
"""

from __future__ import annotations

from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
import threading
from typing import Any
from urllib.parse import urlsplit

from . import __version__
from .monitor import DosimeterMonitor, Snapshot

logger = logging.getLogger(__name__)

READINGS_SCHEMA = "dosimeter.reading.v1"


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat(timespec="milliseconds")


def _age_ms(snapshot: Snapshot) -> int | None:
    if snapshot.age_seconds is None:
        return None
    return int(round(snapshot.age_seconds * 1000))


def health_payload(snapshot: Snapshot) -> dict[str, Any]:
    reading = snapshot.reading
    return {
        "status": "ok",
        "service": "dosimeter-host",
        "version": __version__,
        "device_connected": snapshot.phase == "connected",
        "data_fresh": snapshot.live,
        "phase": snapshot.phase,
        "port": snapshot.port,
        "requested_port": snapshot.requested_port,
        "source": reading.source if reading is not None else None,
        "age_ms": _age_ms(snapshot),
        "last_reading_at": _iso(snapshot.received_at),
        "error": snapshot.error,
    }


def readings_payload(snapshot: Snapshot) -> dict[str, Any] | None:
    """Публичное показание или ``None``, если живых данных нет."""

    reading = snapshot.reading
    if not snapshot.live or reading is None:
        return None
    payload: dict[str, Any] = {
        "schema": READINGS_SCHEMA,
        "port": snapshot.port,
        "received_at": _iso(snapshot.received_at),
        "age_ms": _age_ms(snapshot),
        "data_fresh": True,
    }
    payload.update(reading.to_dict())
    return payload


def no_reading_payload(snapshot: Snapshot) -> dict[str, Any]:
    if snapshot.phase == "paused":
        message = "Live reading unavailable: serial monitoring is paused."
    elif snapshot.phase in ("disconnected", "connecting"):
        message = "Live reading unavailable: dosimeter is not connected. Check GET /api/v1/health."
    else:
        message = "Live reading unavailable: telemetry is stale. Check GET /api/v1/health."
    return {
        "error": "no_live_reading",
        "message": message,
        "device_connected": snapshot.phase == "connected",
        "data_fresh": False,
        "port": snapshot.port,
        "phase": snapshot.phase,
    }


def index_payload() -> dict[str, Any]:
    return {
        "name": "Dosimeter Host API",
        "version": __version__,
        "description": "Read-only HTTP API with live readings from a USB-connected dosimeter.",
        "endpoints": {
            "health": "/api/v1/health",
            "readings": "/api/v1/readings",
        },
    }


class _ApiHandler(BaseHTTPRequestHandler):
    server_version = f"DosimeterHost/{__version__}"
    sys_version = ""

    # ---- служебное ---------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:
        logger.debug("HTTP %s - %s", self.address_string(), fmt % args)

    def _common_headers(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, HEAD, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")

    def _send_json(self, status: int, payload: dict[str, Any], *, head_only: bool = False) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._common_headers()
        if status == 405:
            self.send_header("Allow", "GET, HEAD, OPTIONS")
        self.end_headers()
        if not head_only:
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                logger.debug("Клиент закрыл соединение до отправки ответа")

    def _send_empty(self, status: int) -> None:
        self.send_response(status)
        self.send_header("Content-Length", "0")
        self._common_headers()
        self.end_headers()

    def _path(self) -> str:
        path = urlsplit(self.path).path
        if len(path) > 1:
            path = path.rstrip("/") or "/"
        return path

    # ---- HTTP-методы -------------------------------------------------------
    def do_OPTIONS(self) -> None:  # noqa: N802 (имя задано BaseHTTPRequestHandler)
        self._send_empty(204)

    def do_GET(self) -> None:  # noqa: N802
        self._handle_get(head_only=False)

    def do_HEAD(self) -> None:  # noqa: N802
        self._handle_get(head_only=True)

    def do_POST(self) -> None:  # noqa: N802
        self._send_json(405, {"error": "method_not_allowed", "message": "This API is read-only."})

    do_PUT = do_POST  # noqa: N815
    do_PATCH = do_POST  # noqa: N815
    do_DELETE = do_POST  # noqa: N815

    def _handle_get(self, *, head_only: bool) -> None:
        path = self._path()
        try:
            if path in ("/", "/api/v1"):
                self._send_json(200, index_payload(), head_only=head_only)
            elif path == "/api/v1/health":
                monitor: DosimeterMonitor = self.server.monitor  # type: ignore[attr-defined]
                self._send_json(200, health_payload(monitor.snapshot()), head_only=head_only)
            elif path == "/api/v1/readings":
                monitor = self.server.monitor  # type: ignore[attr-defined]
                snapshot = monitor.snapshot()
                payload = readings_payload(snapshot)
                if payload is None:
                    self._send_json(503, no_reading_payload(snapshot), head_only=head_only)
                else:
                    self._send_json(200, payload, head_only=head_only)
            else:
                self._send_json(
                    404,
                    {"error": "not_found", "message": "Unknown API endpoint.", "path": path},
                    head_only=head_only,
                )
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            logger.debug("Клиент закрыл соединение во время обработки запроса")
        except Exception:
            logger.exception("Ошибка обработки HTTP-запроса %s", path)
            try:
                self._send_json(500, {"error": "internal_error"}, head_only=head_only)
            except Exception:
                logger.debug("Не удалось отправить 500", exc_info=True)


class _HTTPServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, address: tuple[str, int], monitor: DosimeterMonitor) -> None:
        self.monitor = monitor
        super().__init__(address, _ApiHandler)

    def handle_error(self, request: Any, client_address: Any) -> None:
        logger.exception("Необработанная ошибка HTTP-соединения от %s", client_address)


class ApiServer:
    """HTTP-сервер в фоновом потоке; создаётся до запуска GUI."""

    def __init__(self, monitor: DosimeterMonitor, host: str = "127.0.0.1", port: int = 8765) -> None:
        self._monitor = monitor
        self._httpd = _HTTPServer((host, port), monitor)
        self._thread: threading.Thread | None = None
        self._started = False
        self._stopped = False
        self._stop_lock = threading.Lock()

    @property
    def host(self) -> str:
        return str(self._httpd.server_address[0])

    @property
    def port(self) -> int:
        return int(self._httpd.server_address[1])

    @property
    def url_host(self) -> str:
        """Адрес для ссылок: при привязке к 0.0.0.0 локально используем 127.0.0.1."""

        return "127.0.0.1" if self.host in ("0.0.0.0", "") else self.host

    @property
    def base_url(self) -> str:
        return f"http://{self.url_host}:{self.port}"

    @property
    def readings_url(self) -> str:
        return f"{self.base_url}/api/v1/readings"

    @property
    def health_url(self) -> str:
        return f"{self.base_url}/api/v1/health"

    @property
    def is_running(self) -> bool:
        return self._started and not self._stopped and self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self._started:
            return
        self._started = True
        self._thread = threading.Thread(target=self._httpd.serve_forever, kwargs={"poll_interval": 0.1}, name="dosimeter-api", daemon=True)
        self._thread.start()
        logger.info("HTTP API запущен: %s", self.base_url)

    def stop(self) -> None:
        with self._stop_lock:
            if self._stopped:
                return
            self._stopped = True
            was_started = self._started
            thread = self._thread
        if was_started:
            self._httpd.shutdown()
        self._httpd.server_close()
        if was_started and thread is not None and thread is not threading.current_thread():
            thread.join(timeout=2.0)
        logger.info("HTTP API остановлен")


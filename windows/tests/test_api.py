from __future__ import annotations

import json
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

import pytest

from dosimeter_host import __version__
from dosimeter_host.api import READINGS_SCHEMA, ApiServer
from dosimeter_host.monitor import DosimeterMonitor
from dosimeter_host.ports import PortInfo
from helpers import FakeSerial, Listener, dsm1_frame, wait_for

KNOWN_PORT = PortInfo("COM9", "USB-SERIAL CH340", vid=0x1A86, pid=0x7523)
_OPENER = build_opener(ProxyHandler({}))


def _request(url: str, *, method: str = "GET", data: bytes | None = None) -> tuple[int, dict[str, str], bytes]:
    request = Request(url, method=method, data=data)
    try:
        with _OPENER.open(request, timeout=3.0) as response:
            return response.status, {k.lower(): v for k, v in response.headers.items()}, response.read()
    except HTTPError as exc:
        return exc.code, {k.lower(): v for k, v in exc.headers.items()}, exc.read()


def _json(raw: bytes) -> dict:
    return json.loads(raw.decode("utf-8"))


@pytest.fixture
def live_api():
    listener = Listener()
    listener.use(
        lambda n, port: FakeSerial(
            [
                dsm1_frame(
                    seq=10,
                    uptime_ms=10250,
                    dose_rate_dynamic_ur_h=0.4,
                    dose_rate_static_ur_h=0.3,
                    pulses_total=1234,
                    cps=0.3,
                    static_valid=True,
                )
            ]
        )
    )
    monitor = DosimeterMonitor(
        port_lister=lambda: [KNOWN_PORT],
        port_opener=listener,
        handshake_timeout_s=0.5,
        retry_delay_s=5.0,
        read_timeout_s=0.02,
    )
    monitor.start()
    wait_for(lambda: monitor.snapshot().live, message="monitor live")
    server = ApiServer(monitor, "127.0.0.1", 0)
    server.start()
    try:
        yield monitor, server
    finally:
        server.stop()
        monitor.stop()


def test_readings_payload_and_headers(live_api) -> None:
    monitor, server = live_api
    status, headers, raw = _request(server.readings_url)
    assert status == 200
    assert headers["content-type"] == "application/json; charset=utf-8"
    assert headers["cache-control"] == "no-store"
    assert headers["access-control-allow-origin"] == "*"
    assert headers["x-content-type-options"] == "nosniff"

    body = _json(raw)
    assert body["schema"] == READINGS_SCHEMA
    assert body["port"] == "COM9"
    assert body["source"] == "dsm1"
    assert body["protocol_version"] == 1
    assert body["sequence"] == 10
    assert body["uptime_ms"] == 10250
    assert body["data_fresh"] is True
    assert body["sensor_online"] is True
    assert body["calibration_ok"] is True
    assert body["dose_rate_dynamic_ur_h"] == 0.4
    assert body["dose_rate_static_ur_h"] == 0.3
    assert body["pulses_total"] == 1234
    assert body["cps"] == 0.3
    assert body["sensitivity_imp_per_ur"] == 67
    assert body["sensor_firmware_version"] == 1
    assert body["sensor_uptime_s"] == 125
    assert body["warmup_pct"] == 25.0
    assert body["static_valid"] is True
    assert isinstance(body["age_ms"], int) and body["age_ms"] >= 0
    assert isinstance(body["received_at"], str) and "T" in body["received_at"]
    assert monitor.snapshot().port == "COM9"


def test_health_payload(live_api) -> None:
    _, server = live_api
    status, _, raw = _request(server.health_url)
    assert status == 200
    body = _json(raw)
    assert body["status"] == "ok"
    assert body["service"] == "dosimeter-host"
    assert body["version"] == __version__
    assert body["device_connected"] is True
    assert body["data_fresh"] is True
    assert body["phase"] == "connected"
    assert body["port"] == "COM9"
    assert body["requested_port"] is None
    assert body["source"] == "dsm1"
    assert isinstance(body["age_ms"], int)
    assert body["error"] is None
    assert body["last_reading_at"] is not None


def test_index_routes_and_trailing_slash(live_api) -> None:
    _, server = live_api
    for url in (server.base_url + "/", server.base_url + "/api/v1"):
        status, _, raw = _request(url)
        assert status == 200
        body = _json(raw)
        assert body["name"] == "Dosimeter Host API"
        assert body["endpoints"] == {"health": "/api/v1/health", "readings": "/api/v1/readings"}

    status, _, raw = _request(server.readings_url + "/")
    assert status == 200
    assert _json(raw)["schema"] == READINGS_SCHEMA

    status, _, raw = _request(server.health_url + "/")
    assert status == 200
    assert _json(raw)["status"] == "ok"


def test_head_and_options(live_api) -> None:
    _, server = live_api
    status, headers, raw = _request(server.readings_url, method="HEAD")
    assert status == 200
    assert raw == b""
    assert int(headers["content-length"]) > 0
    assert headers["content-type"] == "application/json; charset=utf-8"

    status, headers, raw = _request(server.readings_url, method="OPTIONS")
    assert status == 204
    assert raw == b""
    assert headers["access-control-allow-origin"] == "*"
    assert "GET" in headers["access-control-allow-methods"]


def test_unknown_route_returns_json_404(live_api) -> None:
    _, server = live_api
    status, headers, raw = _request(server.base_url + "/api/v1/nope")
    assert status == 404
    assert headers["content-type"] == "application/json; charset=utf-8"
    body = _json(raw)
    assert body["error"] == "not_found"
    assert body["path"] == "/api/v1/nope"


def test_api_is_read_only(live_api) -> None:
    _, server = live_api
    for method in ("POST", "PUT", "PATCH", "DELETE"):
        status, headers, raw = _request(server.readings_url, method=method, data=b"{}" if method in ("POST", "PUT", "PATCH") else None)
        assert status == 405
        assert "GET" in headers.get("allow", "")
        assert _json(raw)["error"] == "method_not_allowed"


def test_no_live_reading_returns_503() -> None:
    monitor = DosimeterMonitor(port_lister=lambda: [], retry_delay_s=5.0)
    server = ApiServer(monitor, "127.0.0.1", 0)
    server.start()
    try:
        status, headers, raw = _request(server.readings_url)
        assert status == 503
        assert headers["content-type"] == "application/json; charset=utf-8"
        body = _json(raw)
        assert body["error"] == "no_live_reading"
        assert body["device_connected"] is False
        assert body["data_fresh"] is False
        assert "not connected" in body["message"]

        status, _, raw = _request(server.health_url)
        assert status == 200
        health = _json(raw)
        assert health["status"] == "ok"
        assert health["device_connected"] is False
        assert health["data_fresh"] is False
        assert health["phase"] == "disconnected"
    finally:
        server.stop()


def test_paused_monitor_returns_503(live_api) -> None:
    monitor, server = live_api
    assert _request(server.readings_url)[0] == 200
    monitor.disconnect()
    wait_for(lambda: monitor.snapshot().phase == "paused", message="paused")
    status, _, raw = _request(server.readings_url)
    assert status == 503
    body = _json(raw)
    assert body["error"] == "no_live_reading"
    assert body["phase"] == "paused"
    assert "paused" in body["message"]
    health = _json(_request(server.health_url)[2])
    assert health["device_connected"] is False
    assert health["phase"] == "paused"


def test_server_stop_is_idempotent(live_api) -> None:
    _, server = live_api
    server.stop()
    server.stop()
    assert server.is_running is False


from __future__ import annotations

import math
import socket
import time

import pytest

from dosimeter_host.api import ApiServer
from dosimeter_host.monitor import DosimeterMonitor
from dosimeter_host.ports import PortInfo
from dosimeter_host.widget_model import (
    WidgetPoller,
    WidgetReading,
    WidgetState,
    _reading_from_api,
    build_widget_view,
    classify_background,
    fetch_widget_state,
    normalize_api_url,
    validate_thresholds,
)
from helpers import FakeSerial, Listener, dsm1_frame, wait_for

KNOWN_PORT = PortInfo("COM9", "USB-SERIAL CH340", vid=0x1A86, pid=0x7523)
RECEIVED_AT = "2027-01-02T20:15:00.000+03:00"


def _reading(**overrides) -> WidgetReading:
    data = dict(
        dose_rate_dynamic_ur_h=12.5,
        dose_rate_static_ur_h=11.8,
        static_valid=True,
        warmup_pct=100.0,
        sensor_online=True,
        calibration_ok=True,
        source="dsm1",
        sequence=10,
        received_at=RECEIVED_AT,
        age_ms=250,
    )
    data.update(overrides)
    return WidgetReading(**data)


def _state(
    *,
    reading: WidgetReading | None = None,
    api_available: bool = True,
    phase: str | None = "connected",
    fetched: float = 100.0,
    api_base: str | None = "http://127.0.0.1:8765",
) -> WidgetState:
    return WidgetState(api_available, api_base, phase, reading, fetched, None)


def _live_monitor() -> tuple[DosimeterMonitor, Listener]:
    listener = Listener()
    listener.use(
        lambda n, port: FakeSerial(
            [
                dsm1_frame(
                    seq=42,
                    uptime_ms=42000,
                    dose_rate_dynamic_ur_h=0.4,
                    dose_rate_static_ur_h=0.3,
                    static_valid=True,
                    warmup_pct=100.0,
                    pulses_total=1234,
                    cps=0.3,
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
    wait_for(lambda: monitor.snapshot().live, message="widget live monitor")
    return monitor, listener


@pytest.fixture
def live_api():
    monitor, _listener = _live_monitor()
    server = ApiServer(monitor, "127.0.0.1", 0)
    server.start()
    try:
        yield monitor, server
    finally:
        server.stop()
        monitor.stop()


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


# ------------------------------------------------------------------ URL и пороги
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("http://127.0.0.1:8765", "http://127.0.0.1:8765"),
        ("http://127.0.0.1:8765/", "http://127.0.0.1:8765"),
        ("http://127.0.0.1:8765/api/v1", "http://127.0.0.1:8765"),
        ("http://127.0.0.1:8765/api/v1/health", "http://127.0.0.1:8765"),
        ("http://127.0.0.1:8765/api/v1/readings", "http://127.0.0.1:8765"),
        (" HTTP://localhost:9000/api/v1/ ", "http://localhost:9000"),
        ("https://example.test/dosimeter/", "https://example.test/dosimeter"),
    ],
)
def test_normalize_api_url(raw: str, expected: str) -> None:
    assert normalize_api_url(raw) == expected


@pytest.mark.parametrize("raw", ["", "127.0.0.1:8765", "ftp://127.0.0.1:8765", "http://", "/api/v1"])
def test_normalize_api_url_rejects_invalid(raw: str) -> None:
    with pytest.raises(ValueError):
        normalize_api_url(raw)


@pytest.mark.parametrize("warn,danger", [(30, 100), (0, 1), (12.5, 12.6)])
def test_validate_thresholds_ok(warn: float, danger: float) -> None:
    assert validate_thresholds(warn, danger) == (float(warn), float(danger))


@pytest.mark.parametrize(
    "warn,danger",
    [(-1, 100), (100, 100), (100, 30), (float("nan"), 100), (30, float("inf")), ("abc", 100)],
)
def test_validate_thresholds_rejects_invalid(warn: object, danger: object) -> None:
    with pytest.raises(ValueError):
        validate_thresholds(warn, danger)  # type: ignore[arg-type]


# ------------------------------------------------------------------ уровни
def test_classify_background_default_levels() -> None:
    assert classify_background(0.0).key == "typical"
    assert classify_background(29.9).label == "ТИПИЧНЫЙ ФОН"
    assert classify_background(29.9).fg == "#6EE7B7"
    assert classify_background(30.0).key == "elevated"
    assert classify_background(30.0).label == "ПОВЫШЕННЫЙ ФОН"
    assert classify_background(99.9).key == "elevated"
    assert classify_background(100.0).key == "high"
    assert classify_background(100.0).label == "ВЫСОКИЙ ФОН"
    assert classify_background(150.0).fg == "#FDA4AF"


def test_classify_background_custom_thresholds() -> None:
    assert classify_background(25.0, warn=20, danger=60).key == "elevated"
    assert classify_background(10.0, warn=20, danger=60).key == "typical"
    assert classify_background(60.0, warn=20, danger=60).key == "high"


def test_classify_background_rejects_bad_value() -> None:
    for value in (-1.0, float("nan"), float("inf")):
        with pytest.raises(ValueError):
            classify_background(value)


# ------------------------------------------------------------------ разбор readings
def _api_reading_payload(**overrides):
    data = {
        "schema": "dosimeter.reading.v1",
        "port": "COM4",
        "received_at": RECEIVED_AT,
        "age_ms": 120,
        "data_fresh": True,
        "source": "dsm1",
        "protocol_version": 1,
        "sequence": 42,
        "uptime_ms": 42000,
        "sensor_online": True,
        "calibration_ok": True,
        "dose_rate_dynamic_ur_h": 12.5,
        "dose_rate_static_ur_h": 11.8,
        "pulses_total": 100,
        "cps": 0.2,
        "sensitivity_imp_per_ur": 67,
        "sensor_firmware_version": 32,
        "sensor_uptime_s": 600,
        "warmup_pct": 100.0,
        "static_valid": True,
    }
    data.update(overrides)
    return data


def test_reading_from_api_full_and_legacy() -> None:
    reading = _reading_from_api(_api_reading_payload())
    assert reading.dose_rate_dynamic_ur_h == 12.5
    assert reading.dose_rate_static_ur_h == 11.8
    assert reading.static_valid is True
    assert reading.sensor_online is True
    assert reading.calibration_ok is True
    assert reading.source == "dsm1"
    assert reading.sequence == 42
    assert reading.age_ms == 120

    legacy = _reading_from_api(_api_reading_payload(source="legacy_diag", protocol_version=None, sequence=None))
    assert legacy.source == "legacy_diag"
    assert legacy.sequence is None


@pytest.mark.parametrize(
    "changes",
    [
        {"schema": "other"},
        {"data_fresh": False},
        {"source": ""},
        {"received_at": None},
        {"age_ms": "120"},
        {"age_ms": -1},
        {"dose_rate_dynamic_ur_h": True},
        {"dose_rate_dynamic_ur_h": -0.1},
        {"dose_rate_dynamic_ur_h": float("nan")},
        {"warmup_pct": 100.1},
        {"sensor_online": 1},
        {"calibration_ok": "true"},
        {"static_valid": None},
        {"sequence": -5},
        {"sequence": True},
    ],
)
def test_reading_from_api_rejects_invalid(changes) -> None:
    with pytest.raises((ValueError, TypeError)):
        _reading_from_api(_api_reading_payload(**changes))


def test_reading_from_api_rejects_non_object() -> None:
    with pytest.raises(ValueError):
        _reading_from_api([1, 2, 3])


# ------------------------------------------------------------------ HTTP-клиент
def test_fetch_widget_state_live(live_api) -> None:
    _monitor, server = live_api
    state, identified = fetch_widget_state(server.base_url, timeout=2.0)
    assert identified is True
    assert state.api_available is True
    assert state.api_base == server.base_url
    assert state.phase == "connected"
    assert state.error is None
    assert state.reading is not None
    assert state.reading.dose_rate_dynamic_ur_h == 0.4
    assert state.reading.static_valid is True
    assert state.reading.source == "dsm1"
    assert state.reading.sequence == 42
    assert state.reading.age_ms >= 0
    assert math.isfinite(state.fetched_monotonic)


def test_fetch_widget_state_no_live_reading_is_still_identified() -> None:
    monitor = DosimeterMonitor(port_lister=lambda: [], retry_delay_s=5.0)
    server = ApiServer(monitor, "127.0.0.1", 0)
    server.start()
    try:
        state, identified = fetch_widget_state(server.base_url, timeout=2.0)
        assert identified is True
        assert state.api_available is True
        assert state.reading is None
        assert state.phase == "disconnected"
        assert state.error is None
    finally:
        server.stop()


def test_fetch_widget_state_unreachable_port() -> None:
    port = _free_port()
    state, identified = fetch_widget_state(f"http://127.0.0.1:{port}", timeout=0.3)
    assert identified is False
    assert state.api_available is False
    assert state.reading is None


def test_poller_auto_scans_ports(live_api) -> None:
    _monitor, server = live_api
    closed_port = _free_port()
    poller = WidgetPoller(ports=[closed_port, server.port], timeout=0.5)
    state = poller.poll_once()
    assert state.api_available is True
    assert state.api_base == server.base_url
    assert state.reading is not None


def test_poller_explicit_url_only(live_api) -> None:
    _monitor, server = live_api
    poller = WidgetPoller(api_url=server.base_url + "/api/v1/readings", ports=[], timeout=1.0)
    state = poller.poll_once()
    assert state.api_available is True
    assert state.reading is not None


# ------------------------------------------------------------------ модель отображения
def test_view_live_static_valid() -> None:
    state = _state(reading=_reading(), fetched=100.0)
    vm = build_widget_view(state, now_monotonic=100.7, warn=30, danger=100)
    assert vm.value_text == "12,5"
    assert vm.value_dim is False
    assert vm.pill_text == "ТИПИЧНЫЙ ФОН"
    assert vm.pill_fg == "#6EE7B7"
    assert vm.pill_bg == "#123B2E"
    assert vm.bottom_text == "Среднее за 500 с: 11,8 мкР/ч"
    assert vm.bottom_tone == "muted"
    assert vm.updated_text == "обновлено 1,0 с назад"
    assert vm.launch_visible is False
    assert vm.history_key == ("dsm1", RECEIVED_AT, 10)
    assert vm.has_live_reading is True


def test_view_level_boundaries_use_dynamic_value() -> None:
    assert build_widget_view(_state(reading=_reading(dose_rate_dynamic_ur_h=30.0)), now_monotonic=100.2).pill_text == "ПОВЫШЕННЫЙ ФОН"
    high = build_widget_view(_state(reading=_reading(dose_rate_dynamic_ur_h=100.0)), now_monotonic=100.2)
    assert high.pill_text == "ВЫСОКИЙ ФОН"
    assert high.pill_fg == "#FDA4AF"


def test_view_warming_static() -> None:
    vm = build_widget_view(_state(reading=_reading(static_valid=False, warmup_pct=24.6, dose_rate_static_ur_h=0.0)), now_monotonic=100.2)
    assert vm.bottom_text == "Среднее за 500 с: прогрев 25%"


def test_view_calibration_warning() -> None:
    vm = build_widget_view(_state(reading=_reading(calibration_ok=False)), now_monotonic=100.2)
    assert vm.pill_text == "ТИПИЧНЫЙ ФОН"
    assert vm.bottom_text == "Калибровка не подтверждена"
    assert vm.bottom_tone == "warn"


def test_view_sensor_offline() -> None:
    vm = build_widget_view(_state(reading=_reading(sensor_online=False)), now_monotonic=100.2)
    assert vm.value_dim is True
    assert vm.pill_text == "НЕТ СВЯЗИ С ДАТЧИКОМ"
    assert vm.bottom_text == "Показано последнее полученное значение"
    assert vm.bottom_tone == "warn"


def test_view_freshness_text() -> None:
    state = _state(reading=_reading(age_ms=50), fetched=100.0)
    assert build_widget_view(state, now_monotonic=100.1).updated_text == "обновлено только что"
    state = _state(reading=_reading(age_ms=400), fetched=100.0)
    assert build_widget_view(state, now_monotonic=100.0).updated_text == "обновлено 0,4 с назад"


def test_view_api_unavailable() -> None:
    state = _state(reading=None, api_available=False, phase=None, api_base=None)
    vm = build_widget_view(state, now_monotonic=100.0)
    assert vm.value_text == "—"
    assert vm.value_dim is True
    assert vm.pill_text == "НЕТ СВЯЗИ С ПРИЛОЖЕНИЕМ"
    assert vm.pill_fg == "#FDA4AF"
    assert vm.bottom_text == "DosimeterHost не запущен"
    assert vm.launch_visible is True
    assert vm.has_live_reading is False
    assert vm.history_key is None

    vm_no_launch = build_widget_view(state, now_monotonic=100.0, allow_launch=False)
    assert vm_no_launch.launch_visible is False


@pytest.mark.parametrize(
    ("phase", "pill", "bottom"),
    [
        ("connecting", "ПОДКЛЮЧЕНИЕ К ДОЗИМЕТРУ", "Идёт поиск дозиметра по USB"),
        ("paused", "МОНИТОРИНГ ОСТАНОВЛЕН", "Включите мониторинг в DosimeterHost"),
        ("connected", "ОЖИДАНИЕ ДАННЫХ", "Дозиметр подключён, ждём показание"),
        ("disconnected", "НЕТ ДАННЫХ С ДОЗИМЕТРА", "Проверьте подключение дозиметра по USB"),
    ],
)
def test_view_waiting_states(phase: str, pill: str, bottom: str) -> None:
    vm = build_widget_view(_state(reading=None, phase=phase), now_monotonic=100.0)
    assert vm.value_text == "—"
    assert vm.value_dim is True
    assert vm.pill_text == pill
    assert vm.bottom_text == bottom
    assert vm.updated_text == ""
    assert vm.launch_visible is False


def test_view_accepts_custom_thresholds() -> None:
    vm = build_widget_view(_state(reading=_reading(dose_rate_dynamic_ur_h=25.0)), now_monotonic=100.2, warn=20, danger=60)
    assert vm.pill_text == "ПОВЫШЕННЫЙ ФОН"


# ------------------------------------------------------------------ CLI
def test_cli_parser_widget_flags() -> None:
    from dosimeter_host.__main__ import build_parser

    args = build_parser().parse_args(
        ["--widget", "--api-url", "http://127.0.0.1:8765/api/v1/readings", "--warn-level", "25", "--danger-level", "90"]
    )
    assert args.widget is True
    assert args.api_url.endswith("/api/v1/readings")
    assert args.warn_level == 25.0
    assert args.danger_level == 90.0
    defaults = build_parser().parse_args(["--widget"])
    assert defaults.warn_level == 30.0
    assert defaults.danger_level == 100.0
    assert defaults.api_url is None


def test_cli_rejects_inverted_thresholds(capsys) -> None:
    from dosimeter_host.__main__ import main

    with pytest.raises(SystemExit) as exc_info:
        main(["--widget", "--warn-level", "100", "--danger-level", "50"])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert "Порог высокого фона" in captured.err


def test_cli_parser_widget_style() -> None:
    from dosimeter_host.__main__ import build_parser

    parser = build_parser()
    assert parser.parse_args(["--widget"]).widget_style == "classic"
    parsed = parser.parse_args(["--widget", "--widget-style", "fallout"])
    assert parsed.widget_style == "fallout"
    with pytest.raises(SystemExit) as exc_info:
        parser.parse_args(["--widget", "--widget-style", "neon"])
    assert exc_info.value.code == 2


def test_fallout_palette_selection() -> None:
    from dosimeter_host.widget import FALLOUT_PALETTES, fallout_palette_for_pill

    assert fallout_palette_for_pill("#6EE7B7") is FALLOUT_PALETTES["green"]
    assert fallout_palette_for_pill("#FCD34D") is FALLOUT_PALETTES["amber"]
    assert fallout_palette_for_pill("#FDA4AF") is FALLOUT_PALETTES["red"]
    assert fallout_palette_for_pill("#A8B8CE") is FALLOUT_PALETTES["green"]
    for palette in FALLOUT_PALETTES.values():
        assert set(palette) == {"bright", "dim", "glow", "scan", "unlit"}


def test_widget_styles_have_separate_settings_and_geometry() -> None:
    from dosimeter_host.widget import DesktopWidget, FalloutWidget

    assert FalloutWidget.STYLE == "fallout"
    assert DesktopWidget.STYLE == "classic"
    assert FalloutWidget.SETTINGS_FILENAME != DesktopWidget.SETTINGS_FILENAME
    assert FalloutWidget.WINDOW_TITLE != DesktopWidget.WINDOW_TITLE
    assert (FalloutWidget.BASE_W, FalloutWidget.BASE_H) == (404.0, 244.0)


def test_launch_widget_process_passes_style(monkeypatch) -> None:
    from dosimeter_host import widget

    captured: list[tuple[list[str], object]] = []

    def fake_popen(command: list[str], cwd: object) -> str:
        captured.append((command, cwd))
        return "spawned"

    monkeypatch.setattr(widget, "_popen_detached", fake_popen)
    widget.launch_widget_process("fallout")
    widget.launch_widget_process("classic")
    assert captured[0][0][-3:] == ["--widget", "--widget-style", "fallout"]
    assert captured[1][0][-1] == "--widget"
    assert "--widget-style" not in captured[1][0]


def test_launch_widget_process_rejects_unknown_style() -> None:
    from dosimeter_host import widget

    with pytest.raises(ValueError):
        widget.launch_widget_process("neon")


def test_run_widget_rejects_unknown_style() -> None:
    from dosimeter_host.widget import run_widget

    with pytest.raises(ValueError):
        run_widget(style="neon")

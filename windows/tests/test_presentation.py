from __future__ import annotations

from datetime import datetime

from dosimeter_host.monitor import Snapshot
from dosimeter_host.presentation import build_view_model, format_dose, format_pulses
from dosimeter_host.protocol import Reading, parse_line
from helpers import dsm1_frame, legacy_frame


def _reading(**overrides) -> Reading:
    reading = parse_line(dsm1_frame(**overrides))
    assert reading is not None
    return reading


def _legacy(**overrides) -> Reading:
    reading = parse_line(legacy_frame(**overrides))
    assert reading is not None
    return reading


def _snap(
    *,
    phase: str = "connected",
    reading: Reading | None = None,
    live: bool = True,
    port: str | None = "COM4",
    requested_port: str | None = None,
    age: float | None = 0.2,
    error: str | None = None,
) -> Snapshot:
    return Snapshot(
        phase=phase,  # type: ignore[arg-type]
        requested_port=requested_port,
        port=port,
        reading=reading,
        received_at=datetime.now().astimezone(),
        age_seconds=age,
        live=live,
        error=error,
    )


def test_live_warming_reading() -> None:
    vm = build_view_model(_snap(reading=_reading()))
    assert vm.badge_text == "ПОДКЛЮЧЕНО"
    assert vm.badge_tone == "ok"
    assert vm.main_value == "0,4"
    assert vm.main_dim is False
    assert vm.source_text == "COM4 · DSM1 · 1 Гц"
    assert vm.static_value == "Прогрев 25%"
    assert vm.static_caption == "Статическое окно · 500 с"
    assert vm.pulses_value == "1 234"
    assert vm.pulses_caption == "С момента включения"
    assert vm.cps_value == "0,30 имп/с"
    assert vm.cps_caption == "За последний период опроса"
    assert vm.alert_text == "Датчик на связи · калибровка подтверждена"
    assert vm.alert_tone == "ok"
    assert vm.updated_text == "обновлено 0,2 с назад"


def test_static_value_when_window_is_valid() -> None:
    vm = build_view_model(_snap(reading=_reading(static_valid=True, dose_rate_static_ur_h=0.3)))
    assert vm.static_value == "0,3 мкР/ч"


def test_sensor_offline_and_calibration_warnings() -> None:
    reading = _reading(sensor_online=False, calibration_ok=False, dose_rate_dynamic_ur_h=0.1)
    vm = build_view_model(_snap(reading=reading))
    assert vm.badge_text == "НЕТ СВЯЗИ С ДАТЧИКОМ"
    assert vm.badge_tone == "warn"
    assert vm.main_value == "0,1"
    assert vm.main_dim is True
    assert vm.alert_tone == "warn"
    assert "Нет связи с датчиком RadSens" in vm.alert_text
    assert "Калибровка не подтверждена" in vm.alert_text


def test_calibration_warning_only() -> None:
    vm = build_view_model(_snap(reading=_reading(calibration_ok=False)))
    assert vm.badge_text == "ПОДКЛЮЧЕНО"
    assert vm.alert_tone == "warn"
    assert "Калибровка не подтверждена" in vm.alert_text


def test_paused_state_has_no_values() -> None:
    vm = build_view_model(_snap(phase="paused", reading=None, live=False, port=None, age=None))
    assert vm.badge_text == "ОТКЛЮЧЕНО"
    assert vm.badge_tone == "muted"
    assert vm.main_value == "—"
    assert vm.static_value == "—"
    assert vm.pulses_value == "—"
    assert vm.cps_value == "—"
    assert vm.alert_tone == "info"
    assert "Подключение отключено" in vm.alert_text
    assert vm.updated_text == ""
    assert vm.source_text == ""


def test_disconnected_shows_monitor_error() -> None:
    vm = build_view_model(
        _snap(phase="disconnected", reading=None, live=False, port=None, age=None, error="COM4: данные перестали поступать.")
    )
    assert vm.badge_text == "НЕ ПОДКЛЮЧЕНО"
    assert vm.badge_tone == "error"
    assert vm.alert_text == "COM4: данные перестали поступать."
    assert vm.alert_tone == "error"
    assert vm.main_value == "—"


def test_connecting_auto_and_manual() -> None:
    auto = build_view_model(_snap(phase="connecting", reading=None, live=False, port=None, requested_port=None, age=None))
    assert auto.badge_text == "ПОДКЛЮЧЕНИЕ…"
    assert auto.badge_tone == "busy"
    assert auto.alert_text == "Поиск дозиметра на USB…"
    assert auto.source_text == "поиск USB-устройства"

    manual = build_view_model(_snap(phase="connecting", reading=None, live=False, port="COM4", requested_port="COM4", age=None))
    assert manual.alert_text == "Открытие порта COM4…"
    assert manual.source_text == "COM4 · подключение"


def test_legacy_source_label_and_values() -> None:
    vm = build_view_model(_snap(reading=_legacy(dyn=12.5, stat=11.0), port="COM9"))
    assert vm.source_text == "COM9 · диагностика · 5 с"
    assert vm.main_value == "12,5"
    assert vm.static_value == "Прогрев 25%"


def test_legacy_after_500s_static_is_valid() -> None:
    reading = _legacy(up=500, warmup=100.0, dyn=0.1, stat=0.2)
    vm = build_view_model(_snap(reading=reading))
    assert reading.static_valid is True
    assert vm.static_value == "0,2 мкР/ч"


def test_connected_but_stale_loses_values() -> None:
    vm = build_view_model(_snap(reading=_reading(), live=False, age=9.0))
    assert vm.badge_text == "СИГНАЛ ПОТЕРЯН"
    assert vm.badge_tone == "error"
    assert vm.main_value == "—"
    assert vm.static_value == "—"
    assert vm.alert_text == "Данные устарели. Ожидание новых показаний…"
    assert vm.alert_tone == "error"
    assert vm.updated_text == ""


def test_just_updated_text() -> None:
    vm = build_view_model(_snap(reading=_reading(), age=0.01))
    assert vm.updated_text == "обновлено только что"


def test_number_formats() -> None:
    assert format_dose(0.04) == "0,0"
    assert format_dose(0.1) == "0,1"
    assert format_dose(99.94) == "99,9"
    assert format_dose(100.0) == "100"
    assert format_dose(100_000.0) == "100 000"
    assert format_pulses(1_234_567) == "1 234 567"


"""Преобразование снимка состояния в тексты для экрана (без зависимости от tkinter)."""

from __future__ import annotations

from dataclasses import dataclass

from .monitor import Snapshot


@dataclass(frozen=True, slots=True)
class ViewModel:
    badge_text: str
    badge_tone: str  # ok | busy | warn | error | muted
    main_value: str
    main_dim: bool
    source_text: str
    alert_text: str
    alert_tone: str  # none | ok | info | warn | error
    static_value: str
    static_caption: str
    pulses_value: str
    pulses_caption: str
    cps_value: str
    cps_caption: str
    updated_text: str


STATIC_CAPTION = "Статическое окно · 500 с"
PULSES_CAPTION = "С момента включения"
CPS_CAPTION = "За последний период опроса"


def _decimal(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def format_dose(value: float) -> str:
    """Тот же принцип, что на OLED: десятые до 100 мкР/ч, далее целые."""

    if value < 100:
        return _decimal(value, 1)
    if value < 100_000:
        return f"{value:.0f}"
    return f"{value:,.0f}".replace(",", " ")


def format_pulses(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def build_view_model(snapshot: Snapshot) -> ViewModel:
    reading = snapshot.reading
    live = snapshot.live and reading is not None

    # --- индикатор соединения ------------------------------------------------
    if snapshot.phase == "paused":
        badge_text, badge_tone = "ОТКЛЮЧЕНО", "muted"
    elif snapshot.phase == "connecting":
        badge_text, badge_tone = "ПОДКЛЮЧЕНИЕ…", "busy"
    elif snapshot.phase == "disconnected":
        badge_text, badge_tone = "НЕ ПОДКЛЮЧЕНО", "error"
    elif not live:
        badge_text, badge_tone = "СИГНАЛ ПОТЕРЯН", "error"
    elif reading is not None and not reading.sensor_online:
        badge_text, badge_tone = "НЕТ СВЯЗИ С ДАТЧИКОМ", "warn"
    else:
        badge_text, badge_tone = "ПОДКЛЮЧЕНО", "ok"

    # --- источник и предупреждения ------------------------------------------
    source_text = ""
    alert_text = ""
    alert_tone = "none"
    if snapshot.phase == "paused":
        alert_text = "Подключение отключено. Выберите порт и нажмите «Подключиться»."
        alert_tone = "info"
    elif snapshot.phase == "connecting":
        if snapshot.requested_port:
            source_text = f"{snapshot.requested_port} · подключение"
            alert_text = f"Открытие порта {snapshot.requested_port}…"
        else:
            source_text = "поиск USB-устройства"
            alert_text = "Поиск дозиметра на USB…"
        alert_tone = "info"
    elif snapshot.phase == "disconnected":
        alert_text = snapshot.error or "Дозиметр не найден. Подключите его по USB."
        alert_tone = "error"
    elif live and reading is not None:
        protocol_label = "DSM1 · 1 Гц" if reading.source == "dsm1" else "диагностика · 5 с"
        source_text = f"{snapshot.port or 'USB'} · {protocol_label}"
        warnings: list[str] = []
        if not reading.sensor_online:
            warnings.append("Нет связи с датчиком RadSens — показаны последние полученные значения.")
        if not reading.calibration_ok:
            warnings.append("Калибровка не подтверждена — показания могут быть неточными.")
        if warnings:
            alert_text = " ".join(warnings)
            alert_tone = "warn"
        else:
            alert_text = "Датчик на связи · калибровка подтверждена"
            alert_tone = "ok"
    elif snapshot.phase == "connected" and reading is None:
        alert_text = "Нет данных от дозиметра."
        alert_tone = "error"
    else:
        alert_text = "Данные устарели. Ожидание новых показаний…"
        alert_tone = "error"
        if snapshot.port:
            source_text = snapshot.port

    # --- показания ------------------------------------------------------------
    main_value = format_dose(reading.dose_rate_dynamic_ur_h) if live and reading is not None else "—"
    main_dim = not live or reading is None or not reading.sensor_online

    if live and reading is not None:
        if reading.static_valid:
            static_value = f"{format_dose(reading.dose_rate_static_ur_h)} мкР/ч"
        else:
            static_value = f"Прогрев {reading.warmup_pct:.0f}%"
        pulses_value = format_pulses(reading.pulses_total)
        cps_value = f"{_decimal(reading.cps, 2)} имп/с"
    else:
        static_value = "—"
        pulses_value = "—"
        cps_value = "—"

    updated_text = ""
    if live and snapshot.age_seconds is not None:
        if snapshot.age_seconds < 0.05:
            updated_text = "обновлено только что"
        else:
            updated_text = f"обновлено {_decimal(snapshot.age_seconds, 1)} с назад"

    return ViewModel(
        badge_text=badge_text,
        badge_tone=badge_tone,
        main_value=main_value,
        main_dim=main_dim,
        source_text=source_text,
        alert_text=alert_text,
        alert_tone=alert_tone,
        static_value=static_value,
        static_caption=STATIC_CAPTION,
        pulses_value=pulses_value,
        pulses_caption=PULSES_CAPTION,
        cps_value=cps_value,
        cps_caption=CPS_CAPTION,
        updated_text=updated_text,
    )

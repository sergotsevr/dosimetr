"""Модель виджета радиационного фона: HTTP-клиент, уровни и тексты состояния.

Виджет не открывает COM-порт повторно. Он читает уже работающий HTTP API
DosimeterHost и поэтому может быть запущен рядом с основным окном.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import logging
import math
import queue
import threading
import time
from typing import Any, Iterable, Mapping
from urllib.error import HTTPError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import OpenerDirector, ProxyHandler, Request, build_opener

from .presentation import format_dose

logger = logging.getLogger(__name__)

DEFAULT_WIDGET_WARN_UR_H = 30.0
DEFAULT_WIDGET_DANGER_UR_H = 100.0
WIDGET_API_PORTS = tuple(range(8765, 8776))
DEFAULT_POLL_INTERVAL_S = 1.0
DEFAULT_API_TIMEOUT_S = 1.2

READINGS_SCHEMA = "dosimeter.reading.v1"

PILL_MUTED_FG = "#A8B8CE"
PILL_MUTED_BG = "#1C2940"
PILL_WARN_FG = "#FCD34D"
PILL_WARN_BG = "#3F2E0D"
PILL_ERROR_FG = "#FDA4AF"
PILL_ERROR_BG = "#401C25"


def normalize_api_url(url: str) -> str:
    """Привести базовый адрес API к виду ``http://host:port``.

    Принимает адрес основного окна, ``/api/v1``, ``/api/v1/health`` и
    ``/api/v1/readings``: удобный путь для ярлыка или копипасты из README.
    """

    raw = (url or "").strip()
    parts = urlsplit(raw)
    scheme = parts.scheme.lower()
    if scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("Адрес API должен начинаться с http:// или https:// и содержать хост")
    path = parts.path.rstrip("/")
    for suffix in ("/api/v1/readings", "/api/v1/health", "/api/v1"):
        if path.endswith(suffix):
            path = path[: -len(suffix)]
            break
    return urlunsplit((scheme, parts.netloc, path, "", ""))


def validate_thresholds(warn: float, danger: float) -> tuple[float, float]:
    """Проверить пороги оценки фона: 0 <= warn < danger."""

    try:
        warn_value = float(warn)
        danger_value = float(danger)
    except (TypeError, ValueError) as exc:
        raise ValueError("Пороги фона должны быть числами") from exc
    if not math.isfinite(warn_value) or not math.isfinite(danger_value):
        raise ValueError("Пороги фона должны быть конечными числами")
    if warn_value < 0:
        raise ValueError("Порог повышенного фона не может быть отрицательным")
    if danger_value <= warn_value:
        raise ValueError("Порог высокого фона должен быть больше порога повышенного")
    return warn_value, danger_value


@dataclass(frozen=True, slots=True)
class BackgroundLevel:
    key: str  # typical | elevated | high
    label: str
    fg: str
    bg: str


def classify_background(
    value_ur_h: float,
    warn: float = DEFAULT_WIDGET_WARN_UR_H,
    danger: float = DEFAULT_WIDGET_DANGER_UR_H,
) -> BackgroundLevel:
    """Условная оценка фона по динамической мощности дозы, мкР/ч.

    Это не медицинская/радиационная «норма»: пороги заданы пользователем и
    зависят от региона. По умолчанию: <30 — типичный, 30–100 — повышенный,
    >=100 — высокий.
    """

    warn_value, danger_value = validate_thresholds(warn, danger)
    try:
        value = float(value_ur_h)
    except (TypeError, ValueError) as exc:
        raise ValueError("Мощность дозы должна быть числом") from exc
    if not math.isfinite(value) or value < 0:
        raise ValueError("Мощность дозы должна быть неотрицательным конечным числом")
    if value < warn_value:
        return BackgroundLevel("typical", "ТИПИЧНЫЙ ФОН", "#6EE7B7", "#123B2E")
    if value < danger_value:
        return BackgroundLevel("elevated", "ПОВЫШЕННЫЙ ФОН", PILL_WARN_FG, PILL_WARN_BG)
    return BackgroundLevel("high", "ВЫСОКИЙ ФОН", PILL_ERROR_FG, PILL_ERROR_BG)


@dataclass(frozen=True, slots=True)
class WidgetReading:
    dose_rate_dynamic_ur_h: float
    dose_rate_static_ur_h: float
    static_valid: bool
    warmup_pct: float
    sensor_online: bool
    calibration_ok: bool
    source: str
    sequence: int | None
    received_at: str
    age_ms: int


@dataclass(frozen=True, slots=True)
class WidgetState:
    api_available: bool
    api_base: str | None
    phase: str | None
    reading: WidgetReading | None
    fetched_monotonic: float
    error: str | None = None


def _short_error(exc: BaseException) -> str:
    text = " ".join(str(exc).split()) or exc.__class__.__name__
    return text[:200]


def _get_json(opener: OpenerDirector, url: str, timeout: float) -> Any:
    request = Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "DosimeterWidget/1.1"},
    )
    with opener.open(request, timeout=timeout) as response:
        raw = response.read(2_000_000)
    return json.loads(raw.decode("utf-8"))


def _bool_field(data: Mapping[str, Any], key: str) -> bool:
    value = data.get(key)
    if not isinstance(value, bool):
        raise ValueError(f"Поле {key!r} должно быть boolean")
    return value


def _number_field(data: Mapping[str, Any], key: str, *, minimum: float = 0.0, maximum: float | None = None) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Поле {key!r} должно быть числом")
    result = float(value)
    if not math.isfinite(result) or result < minimum or (maximum is not None and result > maximum):
        raise ValueError(f"Поле {key!r} вне допустимого диапазона")
    return result


def _integer_field(data: Mapping[str, Any], key: str, *, optional: bool = False) -> int | None:
    value = data.get(key)
    if value is None and optional:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"Поле {key!r} должно быть неотрицательным целым")
    return value


def _reading_from_api(payload: Any) -> WidgetReading:
    if not isinstance(payload, Mapping):
        raise ValueError("Ответ readings должен быть JSON-объектом")
    if payload.get("schema") != READINGS_SCHEMA:
        raise ValueError("Неизвестная схема readings")
    if _bool_field(payload, "data_fresh") is not True:
        raise ValueError("API вернул несвежее показание")
    source = payload.get("source")
    received_at = payload.get("received_at")
    if not isinstance(source, str) or not source or not isinstance(received_at, str) or not received_at:
        raise ValueError("В ответе readings нет источника или времени получения")
    age_value = _integer_field(payload, "age_ms")
    assert age_value is not None
    return WidgetReading(
        dose_rate_dynamic_ur_h=_number_field(payload, "dose_rate_dynamic_ur_h"),
        dose_rate_static_ur_h=_number_field(payload, "dose_rate_static_ur_h"),
        static_valid=_bool_field(payload, "static_valid"),
        warmup_pct=_number_field(payload, "warmup_pct", minimum=0.0, maximum=100.0),
        sensor_online=_bool_field(payload, "sensor_online"),
        calibration_ok=_bool_field(payload, "calibration_ok"),
        source=source,
        sequence=_integer_field(payload, "sequence", optional=True),
        received_at=received_at,
        age_ms=age_value,
    )


def fetch_widget_state(
    base_url: str,
    *,
    timeout: float = DEFAULT_API_TIMEOUT_S,
    opener: OpenerDirector | None = None,
    warn: float = DEFAULT_WIDGET_WARN_UR_H,
    danger: float = DEFAULT_WIDGET_DANGER_UR_H,
) -> tuple[WidgetState, bool]:
    """Один опрос API.

    Возвращает ``(state, identified)``. ``identified=True`` означает, что по
    адресу ответил именно DosimeterHost; это позволяет автопоиску перебирать
    порты 8765–8775, не принимая посторонний HTTP-сервис за дозиметр.
    """

    validate_thresholds(warn, danger)
    base = normalize_api_url(base_url)
    client = opener or build_opener(ProxyHandler({}))

    def unavailable(reason: str) -> tuple[WidgetState, bool]:
        return WidgetState(False, base, None, None, time.monotonic(), reason), False

    try:
        health = _get_json(client, base + "/api/v1/health", timeout)
    except Exception as exc:
        return unavailable(_short_error(exc))
    if not isinstance(health, Mapping) or health.get("service") != "dosimeter-host" or health.get("status") != "ok":
        return unavailable("По адресу отвечает не API DosimeterHost")

    raw_phase = health.get("phase")
    phase = raw_phase if isinstance(raw_phase, str) else None
    try:
        payload = _get_json(client, base + "/api/v1/readings", timeout)
    except HTTPError as exc:
        if exc.code == 503:
            return WidgetState(True, base, phase, None, time.monotonic(), None), True
        return WidgetState(True, base, phase, None, time.monotonic(), f"HTTP {exc.code}"), True
    except Exception as exc:
        return WidgetState(True, base, phase, None, time.monotonic(), _short_error(exc)), True

    try:
        reading = _reading_from_api(payload)
    except (TypeError, ValueError, KeyError):
        logger.warning("Некорректный ответ /api/v1/readings", exc_info=True)
        return WidgetState(True, base, phase, None, time.monotonic(), "Некорректный ответ API"), True
    return WidgetState(True, base, phase, reading, time.monotonic(), None), True


class WidgetPoller(threading.Thread):
    """Фоновый опрос API с автопоиском портов 8765–8775 на localhost."""

    def __init__(
        self,
        api_url: str | None = None,
        *,
        warn: float = DEFAULT_WIDGET_WARN_UR_H,
        danger: float = DEFAULT_WIDGET_DANGER_UR_H,
        interval: float = DEFAULT_POLL_INTERVAL_S,
        timeout: float = DEFAULT_API_TIMEOUT_S,
        ports: Iterable[int] = WIDGET_API_PORTS,
        opener: OpenerDirector | None = None,
    ) -> None:
        super().__init__(name="dosimeter-widget-poller", daemon=True)
        self.warn, self.danger = validate_thresholds(warn, danger)
        self._explicit_base = normalize_api_url(api_url) if api_url else None
        self._ports = tuple(int(port) for port in ports)
        self._interval = max(0.2, float(interval))
        self._timeout = float(timeout)
        self._opener = opener or build_opener(ProxyHandler({}))
        self._last_base: str | None = None
        self._stop_event = threading.Event()
        self.queue: queue.Queue[WidgetState] = queue.Queue()

    def stop(self) -> None:
        self._stop_event.set()

    def _candidate_bases(self) -> list[str]:
        if self._explicit_base is not None:
            return [self._explicit_base]
        candidates: list[str] = []
        if self._last_base is not None:
            candidates.append(self._last_base)
        for port in self._ports:
            base = f"http://127.0.0.1:{port}"
            if base not in candidates:
                candidates.append(base)
        return candidates

    def poll_once(self) -> WidgetState:
        """Один цикл опроса без запуска потока (удобно для тестов)."""

        last_state: WidgetState | None = None
        if self._explicit_base is not None:
            state, _ = fetch_widget_state(
                self._explicit_base, timeout=self._timeout, opener=self._opener, warn=self.warn, danger=self.danger
            )
            if state.api_available:
                self._last_base = self._explicit_base
            return state

        for base in self._candidate_bases():
            state, identified = fetch_widget_state(base, timeout=self._timeout, opener=self._opener, warn=self.warn, danger=self.danger)
            if identified:
                self._last_base = base
                return state
            last_state = state
        self._last_base = None
        if last_state is not None:
            return last_state
        return WidgetState(False, None, None, None, time.monotonic(), "API DosimeterHost не найден")

    def run(self) -> None:
        while not self._stop_event.is_set():
            started = time.monotonic()
            try:
                state = self.poll_once()
            except Exception as exc:  # поток не должен падать из-за разового сбоя
                logger.exception("Ошибка опроса API в виджете")
                state = WidgetState(False, None, None, None, time.monotonic(), _short_error(exc))
            self.queue.put(state)
            elapsed = time.monotonic() - started
            self._stop_event.wait(max(0.05, self._interval - elapsed))


@dataclass(frozen=True, slots=True)
class WidgetViewModel:
    value_text: str
    value_dim: bool
    pill_text: str
    pill_fg: str
    pill_bg: str
    bottom_text: str
    bottom_tone: str  # muted | warn | accent
    updated_text: str
    launch_visible: bool
    history_key: tuple[str, str, int | None] | None
    has_live_reading: bool


def _decimal(value: float, digits: int) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def build_widget_view(
    state: WidgetState,
    *,
    now_monotonic: float | None = None,
    warn: float = DEFAULT_WIDGET_WARN_UR_H,
    danger: float = DEFAULT_WIDGET_DANGER_UR_H,
    allow_launch: bool = True,
) -> WidgetViewModel:
    """Тексты и цвета для Canvas по последнему состоянию API."""

    validate_thresholds(warn, danger)
    now = time.monotonic() if now_monotonic is None else now_monotonic

    if not state.api_available:
        return WidgetViewModel(
            value_text="—",
            value_dim=True,
            pill_text="НЕТ СВЯЗИ С ПРИЛОЖЕНИЕМ",
            pill_fg=PILL_ERROR_FG,
            pill_bg=PILL_ERROR_BG,
            bottom_text="DosimeterHost не запущен",
            bottom_tone="muted",
            updated_text="",
            launch_visible=allow_launch,
            history_key=None,
            has_live_reading=False,
        )

    reading = state.reading
    if reading is None:
        if state.phase == "connecting":
            pill_text, pill_fg, pill_bg = "ПОДКЛЮЧЕНИЕ К ДОЗИМЕТРУ", PILL_WARN_FG, PILL_WARN_BG
            bottom_text = "Идёт поиск дозиметра по USB"
        elif state.phase == "paused":
            pill_text, pill_fg, pill_bg = "МОНИТОРИНГ ОСТАНОВЛЕН", PILL_MUTED_FG, PILL_MUTED_BG
            bottom_text = "Включите мониторинг в DosimeterHost"
        elif state.phase == "connected":
            pill_text, pill_fg, pill_bg = "ОЖИДАНИЕ ДАННЫХ", PILL_WARN_FG, PILL_WARN_BG
            bottom_text = "Дозиметр подключён, ждём показание"
        else:
            pill_text, pill_fg, pill_bg = "НЕТ ДАННЫХ С ДОЗИМЕТРА", PILL_WARN_FG, PILL_WARN_BG
            bottom_text = "Проверьте подключение дозиметра по USB"
        return WidgetViewModel(
            value_text="—",
            value_dim=True,
            pill_text=pill_text,
            pill_fg=pill_fg,
            pill_bg=pill_bg,
            bottom_text=bottom_text,
            bottom_tone="muted",
            updated_text="",
            launch_visible=False,
            history_key=None,
            has_live_reading=False,
        )

    age_seconds = max(0.0, reading.age_ms / 1000.0 + (now - state.fetched_monotonic))
    if age_seconds < 0.3:
        updated_text = "обновлено только что"
    else:
        updated_text = f"обновлено {_decimal(age_seconds, 1)} с назад"

    if not reading.sensor_online:
        pill_text, pill_fg, pill_bg = "НЕТ СВЯЗИ С ДАТЧИКОМ", PILL_WARN_FG, PILL_WARN_BG
        bottom_text, bottom_tone = "Показано последнее полученное значение", "warn"
        value_dim = True
    else:
        level = classify_background(reading.dose_rate_dynamic_ur_h, warn, danger)
        pill_text, pill_fg, pill_bg = level.label, level.fg, level.bg
        value_dim = False
        if not reading.calibration_ok:
            bottom_text, bottom_tone = "Калибровка не подтверждена", "warn"
        elif reading.static_valid:
            bottom_text = f"Среднее за 500 с: {format_dose(reading.dose_rate_static_ur_h)} мкР/ч"
            bottom_tone = "muted"
        else:
            bottom_text = f"Среднее за 500 с: прогрев {reading.warmup_pct:.0f}%"
            bottom_tone = "muted"

    return WidgetViewModel(
        value_text=format_dose(reading.dose_rate_dynamic_ur_h),
        value_dim=value_dim,
        pill_text=pill_text,
        pill_fg=pill_fg,
        pill_bg=pill_bg,
        bottom_text=bottom_text,
        bottom_tone=bottom_tone,
        updated_text=updated_text,
        launch_visible=False,
        history_key=(reading.source, reading.received_at, reading.sequence),
        has_live_reading=True,
    )


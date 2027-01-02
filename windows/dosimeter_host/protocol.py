"""Разбор строк телеметрии, которые дозиметр передаёт по USB-последовательному порту.

Поддерживаются два формата:

* ``DSM1 {...}`` — основной протокол (одна JSON-строка на измерение, 1 Гц);
* ``[diag] ...`` — диагностическая строка уже прошитого этапа 1 (раз в 5 с).

Модуль не знает о COM-портах и HTTP: только преобразование текста в :class:`Reading`.
"""

from __future__ import annotations

from dataclasses import dataclass
import json
import math
import re
from typing import Any

DSM1_PREFIX = "DSM1 "
LEGACY_PREFIX = "[diag] "
DSM1_PROTOCOL_VERSION = 1


class ProtocolError(ValueError):
    """Строка с известным префиксом не соответствует ожидаемому формату."""


@dataclass(frozen=True, slots=True)
class Reading:
    """Одно показание дозиметра. Значения доз — в мкР/ч, cps — импульсов/с."""

    source: str  # "dsm1" или "legacy_diag"
    protocol_version: int | None
    sequence: int | None
    uptime_ms: int | None
    sensor_online: bool
    calibration_ok: bool
    dose_rate_dynamic_ur_h: float
    dose_rate_static_ur_h: float
    pulses_total: int
    cps: float
    sensitivity_imp_per_ur: int
    sensor_firmware_version: int
    sensor_uptime_s: int
    warmup_pct: float
    static_valid: bool

    def to_dict(self) -> dict[str, Any]:
        """Порядок полей совпадает с публичным JSON API."""

        return {
            "source": self.source,
            "protocol_version": self.protocol_version,
            "sequence": self.sequence,
            "uptime_ms": self.uptime_ms,
            "sensor_online": self.sensor_online,
            "calibration_ok": self.calibration_ok,
            "dose_rate_dynamic_ur_h": self.dose_rate_dynamic_ur_h,
            "dose_rate_static_ur_h": self.dose_rate_static_ur_h,
            "pulses_total": self.pulses_total,
            "cps": self.cps,
            "sensitivity_imp_per_ur": self.sensitivity_imp_per_ur,
            "sensor_firmware_version": self.sensor_firmware_version,
            "sensor_uptime_s": self.sensor_uptime_s,
            "warmup_pct": self.warmup_pct,
            "static_valid": self.static_valid,
        }


_LEGACY_RE = re.compile(
    r"^\[diag\] online=(?P<online>[01]) fw=(?P<fw>\d+) "
    r"sens=(?P<sens_active>\d+)/(?P<sens_target>\d+) calOk=(?P<cal_ok>[01]) "
    r"dyn=(?P<dyn>-?\d+(?:\.\d+)?) stat=(?P<stat>-?\d+(?:\.\d+)?) "
    r"uR/h pulses=(?P<pulses>\d+) cps=(?P<cps>-?\d+(?:\.\d+)?) "
    r"up=(?P<up>\d+)s warmup=(?P<warmup>-?\d+(?:\.\d+)?)%$"
)


def _reject_constant(value: str) -> Any:
    raise ProtocolError(f"Недопустимое число в JSON: {value}")


def _number(data: dict[str, Any], key: str, *, minimum: float | None = 0.0, maximum: float | None = None) -> float:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ProtocolError(f"Поле {key!r} должно быть числом")
    result = float(value)
    if not math.isfinite(result):
        raise ProtocolError(f"Поле {key!r} должно быть конечным числом")
    if minimum is not None and result < minimum:
        raise ProtocolError(f"Поле {key!r} не может быть меньше {minimum}")
    if maximum is not None and result > maximum:
        raise ProtocolError(f"Поле {key!r} не может быть больше {maximum}")
    return result


def _integer(data: dict[str, Any], key: str, *, minimum: int = 0) -> int:
    value = data.get(key)
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError(f"Поле {key!r} должно быть целым числом")
    if value < minimum:
        raise ProtocolError(f"Поле {key!r} не может быть меньше {minimum}")
    return value


def _boolean(data: dict[str, Any], key: str) -> bool:
    value = data.get(key)
    if not isinstance(value, bool):
        raise ProtocolError(f"Поле {key!r} должно быть true или false")
    return value


def _parse_dsm1(payload: str) -> Reading:
    try:
        data = json.loads(payload, parse_constant=_reject_constant)
    except ProtocolError:
        raise
    except (ValueError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"Некорректный JSON в строке DSM1: {exc}") from exc

    if not isinstance(data, dict):
        raise ProtocolError("Строка DSM1 должна содержать JSON-объект")
    if data.get("type") != "reading":
        raise ProtocolError("Неизвестный тип сообщения DSM1")
    protocol = data.get("protocol")
    if isinstance(protocol, bool) or not isinstance(protocol, int):
        raise ProtocolError("Поле 'protocol' должно быть целым числом")
    if protocol != DSM1_PROTOCOL_VERSION:
        raise ProtocolError(f"Неподдерживаемая версия протокола DSM1: {protocol}")

    return Reading(
        source="dsm1",
        protocol_version=protocol,
        sequence=_integer(data, "seq", minimum=0),
        uptime_ms=_integer(data, "uptime_ms"),
        sensor_online=_boolean(data, "sensor_online"),
        calibration_ok=_boolean(data, "calibration_ok"),
        dose_rate_dynamic_ur_h=_number(data, "dose_rate_dynamic_ur_h"),
        dose_rate_static_ur_h=_number(data, "dose_rate_static_ur_h"),
        pulses_total=_integer(data, "pulses_total"),
        cps=_number(data, "cps"),
        sensitivity_imp_per_ur=_integer(data, "sensitivity_imp_per_ur"),
        sensor_firmware_version=_integer(data, "sensor_firmware_version"),
        sensor_uptime_s=_integer(data, "sensor_uptime_s"),
        warmup_pct=_number(data, "warmup_pct", minimum=0.0, maximum=100.0),
        static_valid=_boolean(data, "static_valid"),
    )


def _parse_legacy(line: str) -> Reading:
    match = _LEGACY_RE.match(line)
    if not match:
        raise ProtocolError("Некорректная диагностическая строка [diag]")
    g = match.groupdict()
    online = g["online"] == "1"
    sensor_uptime_s = int(g["up"])
    warmup_pct = min(100.0, max(0.0, float(g["warmup"])))
    return Reading(
        source="legacy_diag",
        protocol_version=None,
        sequence=None,
        uptime_ms=None,
        sensor_online=online,
        calibration_ok=g["cal_ok"] == "1",
        dose_rate_dynamic_ur_h=float(g["dyn"]),
        dose_rate_static_ur_h=float(g["stat"]),
        pulses_total=int(g["pulses"]),
        cps=float(g["cps"]),
        sensitivity_imp_per_ur=int(g["sens_active"]),
        sensor_firmware_version=int(g["fw"]),
        sensor_uptime_s=sensor_uptime_s,
        warmup_pct=warmup_pct,
        # В [diag] нет явного признака; применяем то же правило, что и прошивка.
        static_valid=online and sensor_uptime_s >= 500,
    )


def parse_line(raw: bytes | str) -> Reading | None:
    """Разобрать одну строку.

    Возвращает ``None`` для посторонних строк (отладочный вывод загрузчика и т. п.).
    Если строка начинается с известного префикса, но повреждена, выбрасывается
    :class:`ProtocolError` — такие строки нельзя молча принимать за измерение.
    """

    if isinstance(raw, bytes):
        text = raw.decode("utf-8", errors="replace")
    else:
        text = raw
    line = text.strip()
    if not line:
        return None
    if line.startswith(DSM1_PREFIX):
        return _parse_dsm1(line[len(DSM1_PREFIX):].strip())
    if line.startswith(LEGACY_PREFIX):
        return _parse_legacy(line)
    return None


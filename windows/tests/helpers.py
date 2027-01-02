"""Тестовые двойники COM-порта и генераторы строк телеметрии."""

from __future__ import annotations

import json
import threading
import time
from typing import Any, Callable, TypeVar

T = TypeVar("T")


class FakeSerial:
    """Мини-аналог pyserial: отдаёт заранее заданные куски байтов, затем молчит.

    Если задан ``error``, после опустошения очереди чтение выбрасывает его.
    ``close`` разблокирует ожидающее чтение, как настоящий порт.
    """

    def __init__(self, chunks: list[bytes] | None = None, *, error: Exception | None = None) -> None:
        self._chunks = list(chunks or [])
        self._buffer = bytearray()
        self._condition = threading.Condition()
        self._closed = False
        self._error = error
        self.read_calls = 0

    @property
    def closed(self) -> bool:
        with self._condition:
            return self._closed

    @property
    def in_waiting(self) -> int:
        with self._condition:
            if self._closed:
                return 0
            if self._buffer:
                return len(self._buffer)
            if self._chunks:
                return len(self._chunks[0])
            return 0

    def read(self, size: int = 1) -> bytes:
        with self._condition:
            if self._closed:
                return b""
            self.read_calls += 1
            if not self._buffer and self._chunks:
                self._buffer.extend(self._chunks.pop(0))
            if not self._buffer:
                self._condition.wait(timeout=0.02)
                if self._closed:
                    return b""
                if not self._buffer and self._chunks:
                    self._buffer.extend(self._chunks.pop(0))
            if not self._buffer:
                if self._error is not None:
                    raise self._error
                return b""
            take = max(1, min(size, len(self._buffer)))
            data = bytes(self._buffer[:take])
            del self._buffer[:take]
            return data

    def close(self) -> None:
        with self._condition:
            self._closed = True
            self._condition.notify_all()


class Listener:
    """Набор FakeSerial, которые выдаёт opener по очереди."""

    def __init__(self) -> None:
        self.ports: list[str] = []
        self.connections: list[FakeSerial] = []
        self._factory: Callable[[int, str], FakeSerial] | None = None

    def use(self, factory: Callable[[int, str], FakeSerial]) -> None:
        self._factory = factory

    def __call__(self, port: str, baudrate: int, timeout: float) -> FakeSerial:
        self.ports.append(port)
        if self._factory is None:
            serial = FakeSerial([])
        else:
            serial = self._factory(len(self.ports), port)
        self.connections.append(serial)
        return serial


def sample_reading(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "type": "reading",
        "protocol": 1,
        "seq": 7,
        "uptime_ms": 6210,
        "sensor_online": True,
        "calibration_ok": True,
        "dose_rate_dynamic_ur_h": 0.4,
        "dose_rate_static_ur_h": 0.3,
        "pulses_total": 1234,
        "cps": 0.3,
        "sensitivity_imp_per_ur": 67,
        "sensor_firmware_version": 1,
        "sensor_uptime_s": 125,
        "warmup_pct": 25.0,
        "static_valid": False,
    }
    data.update(overrides)
    return data


def dsm1_frame(**overrides: Any) -> bytes:
    payload = json.dumps(sample_reading(**overrides), ensure_ascii=False, separators=(",", ":"))
    return ("DSM1 " + payload + "\r\n").encode("utf-8")


def legacy_frame(
    *,
    online: int = 1,
    fw: int = 1,
    sens_active: int = 67,
    sens_target: int = 67,
    cal_ok: int = 1,
    dyn: float = 0.4,
    stat: float = 0.3,
    pulses: int = 1234,
    cps: float = 0.3,
    up: int = 125,
    warmup: float = 25.0,
) -> bytes:
    line = (
        f"[diag] online={online} fw={fw} sens={sens_active}/{sens_target} calOk={cal_ok} "
        f"dyn={dyn:.1f} stat={stat:.1f} uR/h pulses={pulses} cps={cps:.2f} "
        f"up={up}s warmup={warmup:.0f}%"
    )
    return (line + "\r\n").encode("utf-8")


def wait_for(predicate: Callable[[], T], *, timeout: float = 3.0, interval: float = 0.01, message: str = "условие") -> T:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        last = predicate()
        if last:
            return last
        time.sleep(interval)
    raise AssertionError(f"Не дождались: {message} (последнее значение: {last!r})")


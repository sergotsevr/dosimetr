"""Фоновое подключение к дозиметру через последовательный порт.

Поток-монитор периодически ищет USB-последовательный адаптер, открывает его,
читает строки DSM1 (или legacy [diag]) и хранит последнее показание. При обрыве
или устаревании данных соединение закрывается и поиск повторяется.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
import threading
import time
from typing import Any, Callable, Literal, Protocol

from .ports import PortInfo, auto_candidates, list_serial_ports
from .protocol import ProtocolError, Reading, parse_line

logger = logging.getLogger(__name__)

Phase = Literal["paused", "disconnected", "connecting", "connected"]

DEFAULT_BAUDRATE = 115200
DEFAULT_DSM1_STALE_S = 6.0
DEFAULT_LEGACY_STALE_S = 15.0
DEFAULT_HANDSHAKE_TIMEOUT_S = 8.0
DEFAULT_RETRY_DELAY_S = 2.0
DEFAULT_READ_TIMEOUT_S = 0.2
MAX_BUFFER_BYTES = 16 * 1024
MAX_LINE_BYTES = 4096


class SerialLike(Protocol):
    """Минимальный интерфейс pyserial, нужный монитору (удобно подменять в тестах)."""

    @property
    def in_waiting(self) -> int: ...

    def read(self, size: int = 1) -> bytes: ...

    def close(self) -> None: ...


PortLister = Callable[[], list[PortInfo]]
PortOpener = Callable[[str, int, float], SerialLike]


def _open_serial_with(serial_api: Any, port: str, baudrate: int, timeout: float) -> SerialLike:
    """Открыть порт через заданный API pyserial, не создавая импульс сброса.

    Важно: DTR/RTS переводятся в False *до* ``open()``. Тогда pyserial при
    настройке DCB сразу выставляет DTR_CONTROL_DISABLE/RTS_CONTROL_DISABLE и не
    дёргает линии после открытия. Если снимать их уже после open(), как было
    раньше, ESP32 на плате с CH340 перезагружается, а RAM-состояние (uptime и
    прогрев 500-секундного статического окна) обнуляется.
    """

    connection = serial_api.Serial()
    connection.port = port
    connection.baudrate = baudrate
    connection.bytesize = serial_api.EIGHTBITS
    connection.parity = serial_api.PARITY_NONE
    connection.stopbits = serial_api.STOPBITS_ONE
    connection.timeout = timeout
    connection.write_timeout = 0.5
    connection.xonxoff = False
    connection.rtscts = False
    connection.dsrdtr = False
    connection.dtr = False
    connection.rts = False
    connection.open()
    try:
        connection.reset_input_buffer()
    except (AttributeError, OSError, ValueError):
        logger.debug("Не удалось очистить входной буфер %s", port, exc_info=True)
    return connection


def open_serial(port: str, baudrate: int, timeout: float) -> SerialLike:
    """Открыть COM-порт, не перезагружая ESP32 и не теряя прогресс калибровки."""

    import serial

    return _open_serial_with(serial, port, baudrate, timeout)


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Согласованная копия состояния для GUI и HTTP-обработчиков."""

    phase: Phase
    requested_port: str | None
    port: str | None
    reading: Reading | None
    received_at: datetime | None
    age_seconds: float | None
    live: bool
    error: str | None


def _short_error(exc: BaseException) -> str:
    text = " ".join(str(exc).split()) or exc.__class__.__name__
    return text[:220]


def _normalize_port(port: str | None) -> str | None:
    if port is None:
        return None
    value = port.strip()
    return value or None


class DosimeterMonitor:
    """Фоновый монитор одного USB-дозиметра."""

    def __init__(
        self,
        requested_port: str | None = None,
        *,
        baudrate: int = DEFAULT_BAUDRATE,
        dsm1_stale_s: float = DEFAULT_DSM1_STALE_S,
        legacy_stale_s: float = DEFAULT_LEGACY_STALE_S,
        handshake_timeout_s: float = DEFAULT_HANDSHAKE_TIMEOUT_S,
        retry_delay_s: float = DEFAULT_RETRY_DELAY_S,
        read_timeout_s: float = DEFAULT_READ_TIMEOUT_S,
        port_lister: PortLister | None = None,
        port_opener: PortOpener | None = None,
    ) -> None:
        self._baudrate = baudrate
        self._dsm1_stale_s = dsm1_stale_s
        self._legacy_stale_s = legacy_stale_s
        self._handshake_timeout_s = handshake_timeout_s
        self._retry_delay_s = retry_delay_s
        self._read_timeout_s = read_timeout_s
        self._port_lister: PortLister = port_lister or list_serial_ports
        self._opener: PortOpener = port_opener or open_serial

        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

        self._enabled = True
        self._requested_port = _normalize_port(requested_port)
        self._generation = 0
        self._phase: Phase = "disconnected"
        self._port: str | None = None
        self._reading: Reading | None = None
        self._received_at: datetime | None = None
        self._received_monotonic: float | None = None
        self._error: str | None = None

    # ------------------------------------------------------------------ управление
    @property
    def enabled(self) -> bool:
        with self._lock:
            return self._enabled

    @property
    def requested_port(self) -> str | None:
        with self._lock:
            return self._requested_port

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            if self._stop.is_set():
                raise RuntimeError("Монитор уже остановлен; создайте новый экземпляр")
            self._thread = threading.Thread(target=self._run, name="dosimeter-serial", daemon=True)
            self._thread.start()

    def stop(self, timeout: float = 4.0) -> None:
        with self._lock:
            self._stop.set()
            self._generation += 1
            thread = self._thread
        self._wake.set()
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout=timeout)
            if thread.is_alive():
                logger.warning("Поток монитора не завершился за %.1f с", timeout)

    def connect(self, port: str | None) -> None:
        """Включить мониторинг: ``None`` — автопоиск, иначе конкретный COM-порт."""

        normalized = _normalize_port(port)
        with self._lock:
            if(
                self._enabled
                and normalized == self._requested_port
                and self._phase in ("connected", "connecting")
            ):
                return
            self._requested_port = normalized
            self._enabled = True
            self._generation += 1
            self._phase = "connecting"
            self._port = normalized
            self._error = None
            self._clear_reading_locked()
        self._wake.set()

    def disconnect(self) -> None:
        """Остановить подключение и не пытаться переподключиться до команды connect()."""

        with self._lock:
            self._enabled = False
            self._generation += 1
            self._phase = "paused"
            self._port = None
            self._error = None
            self._clear_reading_locked()
        self._wake.set()

    # ------------------------------------------------------------------ состояние
    def _clear_reading_locked(self) -> None:
        self._reading = None
        self._received_at = None
        self._received_monotonic = None

    def snapshot(self, now: float | None = None) -> Snapshot:
        """Вернуть согласованную копию состояния; ``live`` учитывает свежесть данных."""

        if now is None:
            now = time.monotonic()
        with self._lock:
            age: float | None = None
            if self._received_monotonic is not None:
                age = max(0.0, now - self._received_monotonic)
            live = False
            if self._phase == "connected" and self._reading is not None and age is not None:
                stale_after = (
                    self._legacy_stale_s
                    if self._reading.source == "legacy_diag"
                    else self._dsm1_stale_s
                )
                live = age <= stale_after
            return Snapshot(
                phase=self._phase,
                requested_port=self._requested_port,
                port=self._port,
                reading=self._reading,
                received_at=self._received_at,
                age_seconds=age,
                live=live,
                error=self._error,
            )

    def _same_generation(self, generation: int) -> bool:
        with self._lock:
            return not self._stop.is_set() and self._enabled and self._generation == generation

    def _wait_for_change(self, generation: int, timeout: float | None) -> None:
        self._wake.clear()
        deadline = None if timeout is None else time.monotonic() + timeout
        while not self._stop.is_set():
            with self._lock:
                if self._generation != generation or not self._enabled:
                    return
            remaining = None if deadline is None else deadline - time.monotonic()
            if remaining is not None and remaining <= 0:
                return
            wait_for = 0.5 if remaining is None else min(remaining, 0.5)
            self._wake.wait(wait_for)
            if self._wake.is_set():
                self._wake.clear()

    # ------------------------------------------------------------------ рабочий поток
    def _run(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                enabled = self._enabled
                requested = self._requested_port
                generation = self._generation

            if not enabled:
                with self._lock:
                    if self._generation == generation:
                        self._phase = "paused"
                        self._port = None
                        self._error = None
                        self._clear_reading_locked()
                self._wait_for_change(generation, None)
                continue

            try:
                ports = self._port_lister()
            except Exception as exc:  # pragma: no cover - зависит от драйверов ОС
                logger.warning("Не удалось получить список COM-портов: %s", exc)
                ports = []
                list_error: str | None = f"Не удалось получить список COM-портов: {_short_error(exc)}"
            else:
                list_error = None

            if requested is not None:
                chosen = [p for p in ports if p.device.casefold() == requested.casefold()]
                if not chosen:
                    chosen = [PortInfo(device=requested)]
            else:
                chosen = auto_candidates(ports)

            if not chosen:
                with self._lock:
                    if self._generation == generation:
                        self._phase = "disconnected"
                        self._port = None
                        self._error = list_error or (
                            "Дозиметр не найден: USB-последовательный порт не обнаружен. "
                            "Подключите дозиметр по USB или выберите порт вручную."
                        )
                        self._clear_reading_locked()
                self._wait_for_change(generation, self._retry_delay_s)
                continue

            errors: list[str] = []
            for port_info in chosen:
                if not self._same_generation(generation):
                    break
                with self._lock:
                    if self._generation != generation:
                        break
                    self._phase = "connecting"
                    self._port = port_info.device
                    self._error = None
                outcome = self._read_from_port(port_info, generation)
                if outcome == "changed":
                    break
                errors.append(outcome)

            if not self._same_generation(generation):
                continue
            with self._lock:
                if self._generation == generation:
                    self._phase = "disconnected"
                    self._port = None
                    self._error = "\n".join(errors) if errors else "Дозиметр не найден."
                    self._clear_reading_locked()
            self._wait_for_change(generation, self._retry_delay_s)

    def _read_from_port(self, port_info: PortInfo, generation: int) -> str:
        device = port_info.device
        try:
            connection = self._opener(device, self._baudrate, self._read_timeout_s)
        except Exception as exc:
            logger.info("Не удалось открыть %s: %s", device, _short_error(exc))
            return f"Не удалось открыть {device}: {_short_error(exc)}"

        logger.info("Порт %s открыт", device)
        opened_at = time.monotonic()
        last_valid_at: float | None = None
        current_source: str | None = None
        seen_dsm1 = False
        announced = False
        buffer = bytearray()

        try:
            while self._same_generation(generation):
                try:
                    waiting = int(connection.in_waiting)
                    chunk = connection.read(waiting if waiting > 0 else 1)
                except Exception as exc:
                    logger.info("Ошибка чтения %s: %s", device, _short_error(exc))
                    return f"{device}: связь потеряна ({_short_error(exc)})."

                now = time.monotonic()
                if chunk:
                    buffer.extend(chunk)
                    if len(buffer) > MAX_BUFFER_BYTES:
                        last_newline = buffer.rfind(b"\n")
                        if last_newline >= 0:
                            del buffer[: last_newline + 1]
                        else:
                            del buffer[:-MAX_LINE_BYTES]

                    while True:
                        newline = buffer.find(b"\n")
                        if newline < 0:
                            break
                        raw = bytes(buffer[:newline])
                        del buffer[: newline + 1]
                        line = raw.decode("utf-8", errors="replace").strip()
                        if not line:
                            continue
                        try:
                            reading = parse_line(line)
                        except ProtocolError as exc:
                            logger.warning("Повреждённая строка телеметрии на %s: %s", device, exc)
                            continue
                        if reading is None:
                            logger.debug("Посторонняя строка на %s: %r", device, line[:160])
                            continue
                        if reading.source == "legacy_diag" and seen_dsm1:
                            # В новой прошивке [diag] идёт параллельно DSM1 и содержит те же
                            # значения, только реже; не позволяем ему перетирать поток 1 Гц.
                            continue
                        if reading.source == "dsm1":
                            seen_dsm1 = True

                        received_at = datetime.now().astimezone()
                        with self._lock:
                            if self._generation != generation or not self._enabled:
                                return "changed"
                            self._phase = "connected"
                            self._port = device
                            self._error = None
                            self._reading = reading
                            self._received_at = received_at
                            self._received_monotonic = now
                        last_valid_at = now
                        current_source = reading.source
                        if not announced:
                            announced = True
                            logger.info(
                                "Телеметрия с %s: источник=%s, датчик=%s, калибровка=%s",
                                device,
                                reading.source,
                                "на связи" if reading.sensor_online else "нет связи",
                                "подтверждена" if reading.calibration_ok else "не подтверждена",
                            )

                if not chunk:
                    now = time.monotonic()
                if last_valid_at is None:
                    if now - opened_at >= self._handshake_timeout_s:
                        return (
                            f"{device}: порт открыт, но дозиметр не отвечает. "
                            "Проверьте прошивку и выбранный порт."
                        )
                else:
                    stale_after = self._legacy_stale_s if current_source == "legacy_diag" else self._dsm1_stale_s
                    if now - last_valid_at > stale_after:
                        return f"{device}: данные перестали поступать."
        finally:
            try:
                connection.close()
            except Exception:
                logger.debug("Ошибка закрытия %s", device, exc_info=True)
        return "changed"

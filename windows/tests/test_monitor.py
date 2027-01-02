from __future__ import annotations

import time

from dosimeter_host.monitor import DosimeterMonitor, Snapshot
from dosimeter_host.ports import PortInfo
from helpers import FakeSerial, Listener, dsm1_frame, legacy_frame, wait_for

KNOWN_PORT = PortInfo("COM9", "USB-SERIAL CH340", vid=0x1A86, pid=0x7523)


def make_monitor(
    listener: Listener,
    ports: list[PortInfo],
    *,
    requested_port: str | None = None,
    **overrides: float,
) -> DosimeterMonitor:
    options: dict[str, float] = {
        "dsm1_stale_s": 5.0,
        "legacy_stale_s": 8.0,
        "handshake_timeout_s": 0.5,
        "retry_delay_s": 0.02,
        "read_timeout_s": 0.02,
    }
    options.update(overrides)
    return DosimeterMonitor(
        requested_port=requested_port,
        port_lister=lambda: list(ports),
        port_opener=listener,
        **options,  # type: ignore[arg-type]
    )


def _live_snapshot(monitor: DosimeterMonitor) -> Snapshot | None:
    snapshot = monitor.snapshot()
    return snapshot if snapshot.live else None


def live(monitor: DosimeterMonitor):
    """Готовый предикат для wait_for: живой снимок или None."""

    return lambda: _live_snapshot(monitor)


def test_auto_connects_known_port_then_pauses() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([dsm1_frame(seq=1), dsm1_frame(seq=2, dose_rate_dynamic_ur_h=0.6)]))
    monitor = make_monitor(listener, [PortInfo("COM1"), KNOWN_PORT])
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (lambda s: s if s.live and s.reading is not None and s.reading.sequence == 2 else None)(monitor.snapshot()),
            message="DSM1 seq=2",
        )
        assert snapshot.phase == "connected"
        assert snapshot.port == "COM9"
        assert snapshot.reading is not None and snapshot.reading.dose_rate_dynamic_ur_h == 0.6
        assert snapshot.error is None
        assert listener.ports == ["COM9"]

        monitor.disconnect()
        paused = wait_for(
            lambda: (lambda s: s if s.phase == "paused" else None)(monitor.snapshot()),
            message="paused",
        )
        assert paused.live is False and paused.reading is None
        wait_for(lambda: listener.connections[0].closed, message="port closed after pause")
        opened = len(listener.ports)
        time.sleep(0.15)
        assert len(listener.ports) == opened
        assert monitor.enabled is False

        # Повторное подключение после паузы снова запускает рабочий цикл.
        monitor.connect(None)
        reconnected = wait_for(live(monitor), message="reconnect")
        assert reconnected.phase == "connected"
        assert len(listener.ports) == opened + 1
    finally:
        monitor.stop()


def test_auto_ignores_unknown_serial_ports() -> None:
    listener = Listener()
    monitor = make_monitor(listener, [PortInfo("COM1", "Serial", vid=None, pid=None)], retry_delay_s=5.0)
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (lambda s: s if s.phase == "disconnected" and s.error else None)(monitor.snapshot()),
            message="no known USB port error",
        )
        assert "не найден" in (snapshot.error or "")
        assert snapshot.live is False
        assert listener.ports == []
    finally:
        monitor.stop()


def test_manual_port_works_even_if_not_allowlisted() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([dsm1_frame(seq=3, dose_rate_dynamic_ur_h=0.7)]))
    monitor = make_monitor(listener, [], requested_port="COM7")
    monitor.start()
    try:
        snapshot = wait_for(live(monitor), message="manual port")
        assert snapshot.port == "COM7"
        assert snapshot.reading is not None and snapshot.reading.sequence == 3
        assert listener.ports == ["COM7"]
    finally:
        monitor.stop()


def test_legacy_diag_is_accepted() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([legacy_frame(dyn=0.4, stat=0.3, pulses=77, cps=0.3, up=125, warmup=25.0)]))
    monitor = make_monitor(listener, [KNOWN_PORT])
    monitor.start()
    try:
        snapshot = wait_for(live(monitor), message="legacy reading")
        assert snapshot.reading is not None
        assert snapshot.reading.source == "legacy_diag"
        assert snapshot.reading.sequence is None
        assert snapshot.reading.pulses_total == 77
        assert snapshot.reading.static_valid is False
        assert snapshot.reading.warmup_pct == 25.0
    finally:
        monitor.stop()


def test_legacy_does_not_override_dsm1_on_same_connection() -> None:
    listener = Listener()
    chunks = [dsm1_frame(seq=1, dose_rate_dynamic_ur_h=0.5) + legacy_frame(dyn=9.9)]
    listener.use(lambda n, port: FakeSerial(chunks))
    monitor = make_monitor(listener, [KNOWN_PORT])
    monitor.start()
    try:
        wait_for(live(monitor), message="dsm1 reading")
        time.sleep(0.1)
        snapshot = monitor.snapshot()
        assert snapshot.reading is not None
        assert snapshot.reading.source == "dsm1"
        assert snapshot.reading.sequence == 1
        assert snapshot.reading.dose_rate_dynamic_ur_h == 0.5
    finally:
        monitor.stop()


def test_bad_and_foreign_lines_are_skipped() -> None:
    listener = Listener()
    garbage = b"ESP-ROM:esp32\r\nDSM1 {broken\r\n[diag] nonsense\r\n"
    listener.use(lambda n, port: FakeSerial([garbage + dsm1_frame(seq=9, dose_rate_dynamic_ur_h=0.8)]))
    monitor = make_monitor(listener, [KNOWN_PORT])
    monitor.start()
    try:
        snapshot = wait_for(live(monitor), message="valid frame after garbage")
        assert snapshot.reading is not None and snapshot.reading.sequence == 9
        assert snapshot.reading.dose_rate_dynamic_ur_h == 0.8
    finally:
        monitor.stop()


def test_reconnect_after_stale_data() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([dsm1_frame(seq=n, uptime_ms=n * 1000)]))
    monitor = make_monitor(listener, [KNOWN_PORT], dsm1_stale_s=0.12, retry_delay_s=0.03)
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (
                lambda s: s
                if s.live and s.reading is not None and s.reading.sequence is not None and s.reading.sequence >= 2
                else None
            )(monitor.snapshot()),
            timeout=4.0,
            message="second connection",
        )
        assert len(listener.ports) >= 2
        assert snapshot.reading is not None and snapshot.reading.sequence >= 2
        assert listener.connections[0].closed
    finally:
        monitor.stop()


def test_reconnect_after_read_error() -> None:
    listener = Listener()

    def factory(n: int, port: str) -> FakeSerial:
        if n == 1:
            return FakeSerial([dsm1_frame(seq=1)], error=OSError("кабель отключён"))
        return FakeSerial([dsm1_frame(seq=2)])

    listener.use(factory)
    monitor = make_monitor(listener, [KNOWN_PORT], retry_delay_s=0.03)
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (
                lambda s: s
                if s.live and s.reading is not None and s.reading.sequence == 2
                else None
            )(monitor.snapshot()),
            timeout=3.0,
            message="reconnected after read error",
        )
        assert len(listener.ports) >= 2
        assert snapshot.port == "COM9"
    finally:
        monitor.stop()


def test_silent_port_reports_handshake_error() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([]))
    monitor = make_monitor(listener, [KNOWN_PORT], handshake_timeout_s=0.12, retry_delay_s=5.0)
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (lambda s: s if s.phase == "disconnected" and s.error else None)(monitor.snapshot()),
            timeout=2.0,
            message="handshake timeout",
        )
        assert "COM9" in (snapshot.error or "")
        assert "не отвечает" in (snapshot.error or "")
        assert snapshot.live is False
        assert listener.connections[0].closed
    finally:
        monitor.stop()


def test_open_error_is_reported() -> None:
    listener = Listener()

    def broken(port: str, baudrate: int, timeout: float) -> FakeSerial:
        raise OSError("доступ к порту запрещён")

    monitor = make_monitor(listener, [KNOWN_PORT], retry_delay_s=5.0)  # type: ignore[arg-type]
    monitor._opener = broken  # type: ignore[assignment]
    monitor.start()
    try:
        snapshot = wait_for(
            lambda: (lambda s: s if s.phase == "disconnected" and s.error else None)(monitor.snapshot()),
            message="open error",
        )
        assert "Не удалось открыть COM9" in (snapshot.error or "")
        assert "доступ к порту запрещён" in (snapshot.error or "")
    finally:
        monitor.stop()


def test_snapshot_has_age_and_not_live_when_stale() -> None:
    listener = Listener()
    listener.use(lambda n, port: FakeSerial([dsm1_frame(seq=1)]))
    monitor = make_monitor(listener, [KNOWN_PORT], dsm1_stale_s=10.0)
    monitor.start()
    try:
        wait_for(live(monitor), message="live")
        snap = monitor.snapshot(now=time.monotonic() + 30.0)
        assert snap.live is False
        assert snap.age_seconds is not None and snap.age_seconds >= 29.9
        assert snap.phase == "connected"
    finally:
        monitor.stop()

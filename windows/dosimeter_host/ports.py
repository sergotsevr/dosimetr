"""Обнаружение COM-портов и выбор кандидатов для автоподключения."""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Iterable

from serial.tools import list_ports

# USB VID:PID переходников, которые встречаются на платах ESP32/Arduino.
# Автопоиск открывает только такие порты; остальные можно выбрать вручную.
KNOWN_USB_SERIAL_IDS: frozenset[tuple[int, int]] = frozenset(
    {
        (0x10C4, 0xEA60),  # Silicon Labs CP2102/CP2109
        (0x10C4, 0xEA70),  # Silicon Labs CP2105
        (0x10C4, 0xEA71),  # Silicon Labs CP2108
        (0x1A86, 0x7523),  # CH340
        (0x1A86, 0x5523),  # CH341 в режиме UART
        (0x1A86, 0x55D3),  # CH343
        (0x1A86, 0x55D4),  # CH9102
        (0x0403, 0x6001),  # FTDI FT232R
        (0x0403, 0x6010),  # FTDI FT2232
        (0x0403, 0x6014),  # FTDI FT232H
        (0x0403, 0x6015),  # FTDI FT230X
        (0x303A, 0x1001),  # Espressif USB Serial/JTAG
        (0x303A, 0x0002),  # Espressif USB CDC
        (0x303A, 0x0003),  # Espressif USB CDC
        (0x067B, 0x2303),  # Prolific PL2303
        (0x04E2, 0x1410),  # Exar XR21V1410
    }
)


@dataclass(frozen=True, slots=True)
class PortInfo:
    device: str
    description: str = ""
    hwid: str = ""
    vid: int | None = None
    pid: int | None = None

    @property
    def is_known_usb_serial(self) -> bool:
        return self.vid is not None and self.pid is not None and (self.vid, self.pid) in KNOWN_USB_SERIAL_IDS


def _natural_sort_key(device: str) -> tuple[int, str, int]:
    match = re.match(r"^(.*?)(\d+)$", device)
    if match:
        return (0, match.group(1).upper(), int(match.group(2)))
    return (1, device.upper(), 0)


def list_serial_ports() -> list[PortInfo]:
    """Вернуть все последовательные порты: известные USB-переходники первыми."""

    result: list[PortInfo] = []
    for port in list_ports.comports():
        result.append(
            PortInfo(
                device=port.device,
                description=port.description or "",
                hwid=port.hwid or "",
                vid=getattr(port, "vid", None),
                pid=getattr(port, "pid", None),
            )
        )
    result.sort(key=lambda p: (not p.is_known_usb_serial, _natural_sort_key(p.device)))
    return result


def auto_candidates(ports: Iterable[PortInfo]) -> list[PortInfo]:
    """Порты, которые безопасно пробовать в режиме автопоиска."""

    return [port for port in ports if port.is_known_usb_serial]


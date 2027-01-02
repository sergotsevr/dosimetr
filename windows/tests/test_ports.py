from __future__ import annotations

from types import SimpleNamespace

from dosimeter_host import ports
from dosimeter_host.ports import PortInfo, auto_candidates, list_serial_ports


def _fake(device: str, *, vid: int | None = None, pid: int | None = None, description: str = "") -> SimpleNamespace:
    return SimpleNamespace(device=device, description=description, hwid="", vid=vid, pid=pid)


def test_list_serial_ports_sorts_usb_known_first(monkeypatch) -> None:
    monkeypatch.setattr(
        ports.list_ports,
        "comports",
        lambda: [
            _fake("COM10", description="Bluetooth"),
            _fake("COM3", vid=0x10C4, pid=0xEA60, description="CP2102"),
            _fake("COM1", description="Serial"),
            _fake("COM4", vid=0x1A86, pid=0x7523, description="CH340"),
        ],
    )
    result = list_serial_ports()
    assert [p.device for p in result] == ["COM3", "COM4", "COM1", "COM10"]
    assert result[0].description == "CP2102"
    assert result[0].is_known_usb_serial is True
    assert result[2].is_known_usb_serial is False


def test_auto_candidates_only_known_usb_serial() -> None:
    candidates = auto_candidates(
        [
            PortInfo("COM1"),
            PortInfo("COM4", vid=0x1A86, pid=0x7523),
            PortInfo("COM5", vid=0x303A, pid=0x1001),
            PortInfo("COM6", vid=0x1234, pid=0x5678),
        ]
    )
    assert [p.device for p in candidates] == ["COM4", "COM5"]


def test_known_usb_serial_requires_both_ids() -> None:
    assert PortInfo("COM1", vid=0x1A86, pid=None).is_known_usb_serial is False
    assert PortInfo("COM1", vid=None, pid=0x7523).is_known_usb_serial is False


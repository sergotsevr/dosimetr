from __future__ import annotations

import json

import pytest

from dosimeter_host.protocol import DSM1_PREFIX, LEGACY_PREFIX, ProtocolError, Reading, parse_line
from helpers import dsm1_frame, legacy_frame, sample_reading


def test_parse_dsm1_full_line() -> None:
    frame = dsm1_frame(
        seq=42,
        uptime_ms=98765,
        dose_rate_dynamic_ur_h=12.5,
        dose_rate_static_ur_h=11.1,
        pulses_total=9001,
        cps=1.25,
        warmup_pct=37.5,
        static_valid=True,
    )
    reading = parse_line(frame)
    assert isinstance(reading, Reading)
    assert reading.source == "dsm1"
    assert reading.protocol_version == 1
    assert reading.sequence == 42
    assert reading.uptime_ms == 98765
    assert reading.sensor_online is True
    assert reading.calibration_ok is True
    assert reading.dose_rate_dynamic_ur_h == 12.5
    assert reading.dose_rate_static_ur_h == 11.1
    assert reading.pulses_total == 9001
    assert reading.cps == 1.25
    assert reading.sensitivity_imp_per_ur == 67
    assert reading.sensor_firmware_version == 1
    assert reading.sensor_uptime_s == 125
    assert reading.warmup_pct == 37.5
    assert reading.static_valid is True


def test_reading_to_dict_has_all_api_fields() -> None:
    data = sample_reading(seq=5, static_valid=True)
    line = DSM1_PREFIX + json.dumps(data, separators=(",", ":"))
    reading = parse_line(line)
    assert reading is not None
    out = reading.to_dict()
    assert out["dose_rate_dynamic_ur_h"] == 0.4
    assert out["static_valid"] is True
    assert out["source"] == "dsm1"
    assert out["protocol_version"] == 1
    assert out["sequence"] == 5
    assert out["uptime_ms"] == 6210
    assert "type" not in out and "protocol" not in out


@pytest.mark.parametrize(
    "line",
    [
        "",
        "   \r\n",
        "ESP-ROM:esp32s3-20210327",
        "[init] display=ok sensor=ok",
        "DSM2 {}",
        "{not telemetry}",
        b"\xff\xfe\x00garbage",
    ],
)
def test_foreign_lines_are_ignored(line: object) -> None:
    assert parse_line(line) is None  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.pop("seq"),
        lambda d: d.update(protocol=2),
        lambda d: d.update(type="event"),
        lambda d: d.update(seq="7"),
        lambda d: d.update(seq=True),
        lambda d: d.update(seq=-1),
        lambda d: d.update(dose_rate_dynamic_ur_h="0.4"),
        lambda d: d.update(dose_rate_dynamic_ur_h=True),
        lambda d: d.update(dose_rate_dynamic_ur_h=float("nan")),
        lambda d: d.update(dose_rate_dynamic_ur_h=-0.1),
        lambda d: d.update(sensor_online=1),
        lambda d: d.update(calibration_ok="true"),
        lambda d: d.update(warmup_pct=101.0),
        lambda d: d.update(pulses_total=1.5),
        lambda d: d.update(static_valid=None),
    ],
)
def test_malformed_dsm1_raises(mutate) -> None:
    data = sample_reading()
    mutate(data)
    payload = json.dumps(data, separators=(",", ":"))
    with pytest.raises(ProtocolError):
        parse_line("DSM1 " + payload)


def test_non_object_and_invalid_json_raise() -> None:
    with pytest.raises(ProtocolError):
        parse_line("DSM1 [1, 2, 3]")
    with pytest.raises(ProtocolError):
        parse_line("DSM1 {broken")


def test_parse_legacy_diag_line() -> None:
    line = b"[diag] online=1 fw=2 sens=67/67 calOk=1 dyn=0.1 stat=0.2 uR/h pulses=55 cps=0.20 up=500s warmup=100%\r\n"
    reading = parse_line(line)
    assert reading is not None
    assert reading.source == "legacy_diag"
    assert reading.protocol_version is None
    assert reading.sequence is None
    assert reading.uptime_ms is None
    assert reading.sensor_online is True
    assert reading.calibration_ok is True
    assert reading.dose_rate_dynamic_ur_h == 0.1
    assert reading.dose_rate_static_ur_h == 0.2
    assert reading.pulses_total == 55
    assert reading.cps == 0.2
    assert reading.sensitivity_imp_per_ur == 67
    assert reading.sensor_firmware_version == 2
    assert reading.sensor_uptime_s == 500
    assert reading.warmup_pct == 100.0
    assert reading.static_valid is True


def test_legacy_warmup_and_offline() -> None:
    frame = legacy_frame(online=0, cal_ok=0, sens_active=0, sens_target=67, up=10, warmup=2.0, dyn=-1.0)
    reading = parse_line(frame)
    assert reading is not None
    assert reading.sensor_online is False
    assert reading.calibration_ok is False
    assert reading.sensitivity_imp_per_ur == 0
    assert reading.static_valid is False
    assert reading.warmup_pct == 2.0
    assert reading.dose_rate_dynamic_ur_h == -1.0


@pytest.mark.parametrize(
    "line",
    [
        "[diag] online=1 fw=1",
        "[diag] online=2 fw=1 sens=67/67 calOk=1 dyn=0.1 stat=0.1 uR/h pulses=0 cps=0.00 up=1s warmup=1%",
        "[diag] online=1 fw=1 sens=67/67 calOk=1 dyn=abc stat=0.1 uR/h pulses=0 cps=0.00 up=1s warmup=1%",
    ],
)
def test_malformed_legacy_raises(line: str) -> None:
    with pytest.raises(ProtocolError):
        parse_line(line)


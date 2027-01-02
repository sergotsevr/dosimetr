"""Проверка последовательности открытия COM-порта без импульса сброса ESP32."""

from __future__ import annotations

from dosimeter_host.monitor import _open_serial_with


class FakeConnection:
    def __init__(self) -> None:
        self.port = None
        self.baudrate = None
        self.bytesize = None
        self.parity = None
        self.stopbits = None
        self.timeout = None
        self.write_timeout = None
        self.xonxoff = True
        self.rtscts = True
        self.dsrdtr = True
        self.opened = False
        self.dtr_at_open = None
        self.rts_at_open = None
        self.dtr_writes: list[bool] = []
        self.rts_writes: list[bool] = []
        self.reset_count = 0
        self._dtr = True
        self._rts = True

    @property
    def dtr(self) -> bool:
        return self._dtr

    @dtr.setter
    def dtr(self, value: bool) -> None:
        self.dtr_writes.append(bool(value))
        self._dtr = bool(value)

    @property
    def rts(self) -> bool:
        return self._rts

    @rts.setter
    def rts(self, value: bool) -> None:
        self.rts_writes.append(bool(value))
        self._rts = bool(value)

    def open(self) -> None:
        self.opened = True
        self.dtr_at_open = self._dtr
        self.rts_at_open = self._rts

    def reset_input_buffer(self) -> None:
        self.reset_count += 1

    def close(self) -> None:
        pass


class FakeSerialModule:
    EIGHTBITS = 8
    PARITY_NONE = "N"
    STOPBITS_ONE = 1

    def __init__(self) -> None:
        self.instances: list[FakeConnection] = []

    def Serial(self) -> FakeConnection:
        connection = FakeConnection()
        self.instances.append(connection)
        return connection


def test_dtr_and_rts_are_low_before_open() -> None:
    fake = FakeSerialModule()
    connection = _open_serial_with(fake, "COM9", 115200, 0.2)
    assert isinstance(connection, FakeConnection)
    assert connection.opened is True
    # Главное: на момент open() линии уже сняты. Старый код выставлял их
    # после open(), что давало импульс сброса ESP32.
    assert connection.dtr_at_open is False
    assert connection.rts_at_open is False
    assert connection.dtr_writes == [False]
    assert connection.rts_writes == [False]


def test_serial_parameters_and_buffer_cleared() -> None:
    fake = FakeSerialModule()
    connection = _open_serial_with(fake, "COM9", 57600, 0.25)
    assert fake.instances == [connection]
    assert connection.port == "COM9"
    assert connection.baudrate == 57600
    assert connection.bytesize == 8
    assert connection.parity == "N"
    assert connection.stopbits == 1
    assert connection.timeout == 0.25
    assert connection.write_timeout == 0.5
    assert connection.xonxoff is False
    assert connection.rtscts is False
    assert connection.dsrdtr is False
    assert connection.reset_count == 1


def test_pyserial_not_constructed_with_automatic_open() -> None:
    """Serial() вызывается без port=, иначе pyserial откроет порт до настройки DTR/RTS."""

    fake = FakeSerialModule()
    _open_serial_with(fake, "COM9", 115200, 0.2)
    connection = fake.instances[0]
    # port выставляется уже после создания объекта, а open() вызывается кодом
    # монитора явно и только после dtr/rts=false.
    assert connection.opened is True
    assert connection.dtr_at_open is False


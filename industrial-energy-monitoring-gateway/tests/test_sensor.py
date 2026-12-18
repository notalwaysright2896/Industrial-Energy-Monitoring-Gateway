"""Sensor tests with a fake Modbus client (no network needed)."""
import pytest
from pymodbus.exceptions import ConnectionException, ModbusIOException
from pymodbus.pdu import ExceptionResponse
from pymodbus.register_read_message import ReadInputRegistersResponse

from ecoadapt_exporter.config import ModbusConfig
from ecoadapt_exporter.sensor import EcoAdaptSensor, SensorError

CFG = ModbusConfig(host="test", port=502, unit_id=1, timeout_s=1.0,
                   connector=1, channel=1)

# Register contents taken from the sample output of the boilerplate
SAMPLE = {0: 514, 1: 2, 2: 30, 3: 44285, 4: 17639, 8: 1,
          352: 49709, 353: 17262, 424: 54339, 425: 16973}


class FakeClient:
    """Mimics ModbusTcpClient.read_input_registers. `behaviour` can be:
    None (answer from SAMPLE), an exception class to raise, or a response to return."""

    def __init__(self, behaviour=None):
        self.behaviour = behaviour
        self.closed = False

    def read_input_registers(self, address, count, unit):
        if isinstance(self.behaviour, type) and issubclass(self.behaviour, Exception):
            raise self.behaviour("simulated failure")
        if self.behaviour is not None:
            return self.behaviour
        return ReadInputRegistersResponse([SAMPLE[a] for a in range(address, address + count)])

    def close(self):
        self.closed = True


def test_read_values_from_sample():
    voltage, frequency = EcoAdaptSensor(CFG, FakeClient()).read_values()
    assert voltage == pytest.approx(238.76, abs=0.01)
    assert frequency == pytest.approx(51.46, abs=0.01)


def test_read_device_info_from_sample():
    info = EcoAdaptSensor(CFG, FakeClient()).read_device_info()
    assert info.software_version == "2.2"
    assert info.table_version == 2 and info.is_supported
    assert info.mac_address == "00:1E:AC:FD:44:E7"
    assert info.circuit_mode == "single phase"


def test_unreachable_sensor_raises_sensor_error_and_closes():
    client = FakeClient(ConnectionException)
    with pytest.raises(SensorError):
        EcoAdaptSensor(CFG, client).read_values()
    assert client.closed


def test_timeout_raises_sensor_error_and_closes():
    client = FakeClient(ModbusIOException("no response"))
    with pytest.raises(SensorError):
        EcoAdaptSensor(CFG, client).read_values()
    assert client.closed


def test_modbus_exception_code_keeps_connection_open():
    # The device answered (illegal address): the link itself is fine.
    client = FakeClient(ExceptionResponse(0x04, 0x02))
    with pytest.raises(SensorError):
        EcoAdaptSensor(CFG, client).read_values()
    assert not client.closed


def test_unexpected_library_error_becomes_sensor_error():
    # e.g. a malformed frame making pymodbus raise something unexpected
    client = FakeClient(IndexError)
    with pytest.raises(SensorError, match="Unexpected error"):
        EcoAdaptSensor(CFG, client).read_values()
    assert client.closed

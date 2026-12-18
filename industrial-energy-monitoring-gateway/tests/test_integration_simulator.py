"""
Integration tests: the real pymodbus client (through EcoAdaptSensor) against
the simulator over a real TCP socket on localhost. This checks what the unit
tests with a fake client cannot: that the actual Modbus traffic, addressing
and word order work end to end.
"""
import threading

import pytest

from ecoadapt_exporter.acquisition import STATUS_INVALID, STATUS_OK, STATUS_READ_ERROR, acquire
from ecoadapt_exporter.config import ModbusConfig, load_config
from ecoadapt_exporter.sensor import EcoAdaptSensor
from ecoadapt_exporter.simulator import create_server

CONFIG = load_config("config.json")


def modbus_cfg(port):
    return ModbusConfig(host="127.0.0.1", port=port, unit_id=1, timeout_s=1.0,
                        connector=1, channel=1)


@pytest.fixture
def simulator(request):
    """Start a simulator on a free port in a background thread."""
    swap_words = getattr(request, "param", False)
    server = create_server("127.0.0.1", 0, swap_words=swap_words)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def test_device_info_over_tcp(simulator):
    sensor = EcoAdaptSensor(modbus_cfg(simulator.server_address[1]))
    info = sensor.read_device_info()
    sensor.close()
    assert info.software_version == "2.2"
    assert info.is_supported
    assert info.mac_address == "00:1E:AC:FD:44:E7"


def test_measurement_over_tcp(simulator):
    sensor = EcoAdaptSensor(modbus_cfg(simulator.server_address[1]))
    m = acquire(sensor, CONFIG)
    sensor.close()
    assert m.status == STATUS_OK
    assert m.voltage_v == pytest.approx(238.76, abs=0.01)
    assert m.frequency_hz == pytest.approx(51.46, abs=0.01)


@pytest.mark.parametrize("simulator", [True], indirect=True)
def test_wrong_word_order_is_flagged_invalid(simulator):
    sensor = EcoAdaptSensor(modbus_cfg(simulator.server_address[1]))
    m = acquire(sensor, CONFIG)
    sensor.close()
    assert m.status == STATUS_INVALID
    assert m.voltage_v is None and m.frequency_hz is None


def test_sensor_unreachable_then_recovers():
    # Reserve a free port, but do not serve yet: the sensor is "unplugged".
    server = create_server("127.0.0.1", 0)
    port = server.server_address[1]
    server.server_close()

    sensor = EcoAdaptSensor(modbus_cfg(port))
    assert acquire(sensor, CONFIG).status == STATUS_READ_ERROR

    # "Plug the sensor back in": same port, and the same sensor object recovers.
    server = create_server("127.0.0.1", port)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        assert acquire(sensor, CONFIG).status == STATUS_OK
    finally:
        sensor.close()
        server.shutdown()
        server.server_close()

import math

from ecoadapt_exporter.acquisition import (
    STATUS_INVALID,
    STATUS_OK,
    STATUS_READ_ERROR,
    acquire,
    build_measurement,
)
from ecoadapt_exporter.config import load_config
from ecoadapt_exporter.sensor import SensorError

CONFIG = load_config("config.json")  # voltage 0..440 V, frequency 45..65 Hz
TS = "2026-10-08T10:00:00.000+00:00"


def test_plausible_values_are_ok():
    m = build_measurement(TS, 238.758, 51.457, CONFIG)
    assert m.status == STATUS_OK
    assert m.voltage_v == 238.758 and m.frequency_hz == 51.457
    assert m.errors == ()


def test_real_overvoltage_is_not_hidden():
    # 280 V is abnormal for the grid but physically possible: the bridge
    # must report it; judging grid quality is the backend's job.
    assert build_measurement(TS, 280.0, 50.0, CONFIG).status == STATUS_OK


def test_three_phase_without_neutral_and_60hz_grid_are_ok():
    # Line-to-line ~400 V (manual: max 400 Vrms L-L), 60 Hz networks.
    assert build_measurement(TS, 400.0, 60.0, CONFIG).status == STATUS_OK


def test_garbage_value_is_nulled_and_reported():
    m = build_measurement(TS, 8.1e10, 50.0, CONFIG)  # wrong word order garbage
    assert m.status == STATUS_INVALID
    assert m.voltage_v is None
    assert m.frequency_hz == 50.0  # the valid value is still sent
    assert "voltage_v=8.1e+10" in m.errors[0]


def test_negative_voltage_is_invalid():
    m = build_measurement(TS, -43.3, 50.0, CONFIG)  # the swapped-words value
    assert m.status == STATUS_INVALID and m.voltage_v is None


def test_nan_is_invalid():
    m = build_measurement(TS, math.nan, 50.0, CONFIG)
    assert m.status == STATUS_INVALID and m.voltage_v is None


class BrokenSensor:
    def read_values(self):
        raise SensorError("Cannot read register 352: timeout")


def test_read_error_becomes_a_measurement():
    m = acquire(BrokenSensor(), CONFIG)
    assert m.status == STATUS_READ_ERROR
    assert m.voltage_v is None and m.frequency_hz is None
    assert "timeout" in m.errors[0]

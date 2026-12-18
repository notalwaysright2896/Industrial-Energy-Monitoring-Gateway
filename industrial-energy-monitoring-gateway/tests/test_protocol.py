import json
import math

import pytest

from ecoadapt_exporter.acquisition import Measurement
from ecoadapt_exporter.protocol import MessageFactory
from ecoadapt_exporter.sensor import DeviceInfo

TS = "2026-10-08T10:00:00.000+00:00"


def test_measurement_message_fields():
    factory = MessageFactory("bridge-001")
    msg = json.loads(factory.measurement(
        Measurement(TS, "invalid", None, 50.0, ("voltage_v=8.1e+10 outside ...",))))
    assert msg["type"] == "measurement"
    assert msg["device_id"] == "bridge-001"
    assert msg["seq"] == 1
    assert msg["voltage_v"] is None  # JSON null
    assert msg["frequency_hz"] == 50.0
    assert msg["errors"] == ["voltage_v=8.1e+10 outside ..."]


def test_seq_increments_and_boot_id_is_stable():
    factory = MessageFactory("bridge-001")
    info = DeviceInfo("2.2", 2, "00:1E:AC:FD:44:E7", "single phase")
    first = json.loads(factory.device_info(info, TS))
    second = json.loads(factory.measurement(Measurement(TS, "ok", 230.0, 50.0)))
    assert (first["seq"], second["seq"]) == (1, 2)
    assert first["boot_id"] == second["boot_id"]


def test_each_start_gets_a_new_boot_id():
    assert MessageFactory("b").boot_id != MessageFactory("b").boot_id


def test_nan_is_never_written_as_invalid_json():
    with pytest.raises(ValueError):
        MessageFactory("b").measurement(Measurement(TS, "ok", math.nan, 50.0))

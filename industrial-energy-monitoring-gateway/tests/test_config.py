import copy
import json

import pytest

from ecoadapt_exporter.config import ConfigError, load_config

VALID = {
    "device_id": "bridge-test",
    "modbus": {"host": "127.0.0.1", "port": 5020, "unit_id": 1,
               "timeout_s": 1.0, "connector": 1, "channel": 1},
    "sampling": {"period_s": 5.0},
    "validation": {"voltage_v": [180.0, 260.0], "frequency_hz": [45.0, 55.0]},
    "server": {"url": "ws://127.0.0.1:9000", "subprotocol": "test.v1",
               "reconnect_min_s": 1.0, "reconnect_max_s": 60.0},
    "buffer": {"max_messages": 100},
}


def write(tmp_path, data):
    path = tmp_path / "config.json"
    path.write_text(json.dumps(data))
    return str(path)


def test_valid_config_loads(tmp_path):
    config = load_config(write(tmp_path, VALID))
    assert config.modbus.connector == 1
    assert config.voltage_range_v == (180.0, 260.0)


def test_shipped_example_config_is_valid():
    load_config("config.json")


def test_missing_file():
    with pytest.raises(ConfigError, match="Cannot read"):
        load_config("does-not-exist.json")


def test_missing_key(tmp_path):
    data = copy.deepcopy(VALID)
    del data["modbus"]["host"]
    with pytest.raises(ConfigError, match="Missing key"):
        load_config(write(tmp_path, data))


def test_out_of_range_values_are_all_reported(tmp_path):
    data = copy.deepcopy(VALID)
    data["modbus"]["connector"] = 7
    data["modbus"]["channel"] = 0
    with pytest.raises(ConfigError) as exc:
        load_config(write(tmp_path, data))
    assert "connector" in str(exc.value)
    assert "channel" in str(exc.value)


def test_timeout_must_be_shorter_than_period(tmp_path):
    data = copy.deepcopy(VALID)
    data["modbus"]["timeout_s"] = 10.0
    with pytest.raises(ConfigError, match="timeout_s must be smaller"):
        load_config(write(tmp_path, data))


def test_bad_range_names_the_field(tmp_path):
    data = copy.deepcopy(VALID)
    data["validation"]["voltage_v"] = [180.0, 220.0, 260.0]
    with pytest.raises(ConfigError, match="validation.voltage_v must be a list"):
        load_config(write(tmp_path, data))


@pytest.mark.parametrize("section, key, value", [
    ("sampling", "period_s", float("nan")),   # JSON accepts NaN; NaN passes "<= 0" checks
    ("sampling", "period_s", float("inf")),
    ("modbus", "connector", 1.7),             # int(1.7) would silently become 1
    ("modbus", "port", True),                 # int(True) would silently become 1
    ("modbus", "host", None),                 # str(None) would silently become "None"
])
def test_wrong_types_are_rejected_not_coerced(tmp_path, section, key, value):
    data = copy.deepcopy(VALID)
    data[section][key] = value
    with pytest.raises(ConfigError, match=f"{section}.{key}"):
        load_config(write(tmp_path, data))


def test_nan_in_validation_range_is_rejected(tmp_path):
    data = copy.deepcopy(VALID)
    data["validation"]["voltage_v"] = [float("nan"), 440.0]
    with pytest.raises(ConfigError, match="validation.voltage_v"):
        load_config(write(tmp_path, data))


def test_empty_device_id_is_rejected(tmp_path):
    data = copy.deepcopy(VALID)
    data["device_id"] = "  "
    with pytest.raises(ConfigError, match="device_id"):
        load_config(write(tmp_path, data))

"""
Configuration loading and validation.

Everything that changes between sites (sensor IP, which circuit to read, server
URL, thresholds...) lives in a JSON file, so the same code can be deployed to
every bridge. JSON was chosen because its parser is in the standard library:
no extra dependency has to be installed on the bridges.

The file is validated once at startup ("fail fast"): a typo in the config
should stop the program with a clear message, not cause strange behaviour
hours later in the field.
"""
import json
import math
from dataclasses import dataclass
from typing import List, Tuple

from .registers import CHANNELS_PER_CONNECTOR, NUM_CONNECTORS


class ConfigError(Exception):
    """The configuration file is missing, malformed or contains invalid values."""


@dataclass(frozen=True)
class ModbusConfig:
    host: str
    port: int
    unit_id: int
    timeout_s: float
    connector: int  # 1..6
    channel: int  # 1..3


@dataclass(frozen=True)
class ServerConfig:
    url: str
    subprotocol: str
    reconnect_min_s: float
    reconnect_max_s: float


@dataclass(frozen=True)
class Config:
    device_id: str
    modbus: ModbusConfig
    period_s: float
    voltage_range_v: Tuple[float, float]
    frequency_range_hz: Tuple[float, float]
    server: ServerConfig
    buffer_max_messages: int


def load_config(path: str) -> Config:
    """Read, parse and validate the configuration file. Raises ConfigError."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except OSError as e:
        raise ConfigError(f"Cannot read config file '{path}': {e}")
    except json.JSONDecodeError as e:
        raise ConfigError(f"Invalid JSON in '{path}': {e}")

    try:
        config = _parse(raw)
    except KeyError as e:
        raise ConfigError(f"Missing key in '{path}': {e}")
    except (TypeError, ValueError) as e:
        raise ConfigError(f"Wrong value type in '{path}': {e}")

    errors = _validate(config)
    if errors:
        raise ConfigError(f"Invalid values in '{path}':\n  - " + "\n  - ".join(errors))
    return config


def _parse(raw: dict) -> Config:
    """Convert the raw JSON dict into typed dataclasses."""
    m = raw["modbus"]
    s = raw["server"]
    return Config(
        device_id=_str(raw["device_id"], "device_id"),
        modbus=ModbusConfig(
            host=_str(m["host"], "modbus.host"),
            port=_int(m["port"], "modbus.port"),
            unit_id=_int(m["unit_id"], "modbus.unit_id"),
            timeout_s=_float(m["timeout_s"], "modbus.timeout_s"),
            connector=_int(m["connector"], "modbus.connector"),
            channel=_int(m["channel"], "modbus.channel"),
        ),
        period_s=_float(raw["sampling"]["period_s"], "sampling.period_s"),
        voltage_range_v=_range(raw["validation"]["voltage_v"], "validation.voltage_v"),
        frequency_range_hz=_range(raw["validation"]["frequency_hz"], "validation.frequency_hz"),
        server=ServerConfig(
            url=_str(s["url"], "server.url"),
            subprotocol=_str(s["subprotocol"], "server.subprotocol"),
            reconnect_min_s=_float(s["reconnect_min_s"], "server.reconnect_min_s"),
            reconnect_max_s=_float(s["reconnect_max_s"], "server.reconnect_max_s"),
        ),
        buffer_max_messages=_int(raw["buffer"]["max_messages"], "buffer.max_messages"),
    )


def _str(value, name: str) -> str:
    """Strict string: str(None) would silently give 'None'."""
    if not isinstance(value, str):
        raise ValueError(f"{name} must be a string, got {value!r}")
    return value


def _int(value, name: str) -> int:
    """Strict int: int(1.7) would silently give 1, int(True) would give 1."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{name} must be an integer, got {value!r}")
    return value


def _float(value, name: str) -> float:
    """Strict finite number. Python's JSON parser accepts NaN and Infinity,
    and NaN passes every "<= 0" check, so it must be rejected explicitly."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) \
            or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number, got {value!r}")
    return float(value)


def _range(value, name: str) -> Tuple[float, float]:
    """Convert a JSON list [min, max] into a tuple of two finite floats."""
    try:
        low, high = value
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be a list [min, max], got {value!r}")
    return _float(low, name + "[0]"), _float(high, name + "[1]")


def _validate(c: Config) -> List[str]:
    """Return a list of human-readable problems (empty list = valid)."""
    errors = []
    m = c.modbus

    if not 1 <= m.connector <= NUM_CONNECTORS:
        errors.append(f"modbus.connector must be 1..{NUM_CONNECTORS}, got {m.connector}")
    if not 1 <= m.channel <= CHANNELS_PER_CONNECTOR:
        errors.append(f"modbus.channel must be 1..{CHANNELS_PER_CONNECTOR}, got {m.channel}")
    if not 1 <= m.port <= 65535:
        errors.append(f"modbus.port must be 1..65535, got {m.port}")
    if m.timeout_s <= 0:
        errors.append("modbus.timeout_s must be > 0")

    if c.period_s <= 0:
        errors.append("sampling.period_s must be > 0")
    elif m.timeout_s >= c.period_s:
        # A read that times out must finish before the next one is due.
        errors.append("modbus.timeout_s must be smaller than sampling.period_s")

    for name, (low, high) in (("voltage_v", c.voltage_range_v),
                              ("frequency_hz", c.frequency_range_hz)):
        if low >= high:
            errors.append(f"validation.{name}: min must be smaller than max")

    sv = c.server
    if not sv.url.startswith(("ws://", "wss://")):
        errors.append("server.url must start with ws:// or wss://")
    if not sv.subprotocol:
        errors.append("server.subprotocol must not be empty")
    if not c.device_id.strip():
        errors.append("device_id must not be empty")
    if sv.reconnect_min_s <= 0 or sv.reconnect_max_s < sv.reconnect_min_s:
        errors.append("server reconnect delays must satisfy 0 < min <= max")

    if c.buffer_max_messages <= 0:
        errors.append("buffer.max_messages must be > 0")

    return errors

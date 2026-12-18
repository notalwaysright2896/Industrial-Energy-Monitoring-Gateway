"""
One acquisition = timestamp + read + validation -> Measurement.

Every acquisition produces a Measurement, also when something goes wrong, so
the backend can tell three situations apart:
  - "ok":         both values read and plausible
  - "invalid":    read, but at least one value is not plausible
                  (e.g. decoding garbage); that value is sent as null and
                  the raw value is kept in `errors` for diagnosis
  - "read_error": the sensor could not be read (unreachable, timeout...)
Silently dropping bad readings would make "sensor broken" look the same as
"bridge offline" on the backend.
"""
import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Tuple

from .config import Config
from .sensor import EcoAdaptSensor, SensorError

STATUS_OK = "ok"
STATUS_INVALID = "invalid"
STATUS_READ_ERROR = "read_error"


@dataclass(frozen=True)
class Measurement:
    timestamp: str  # UTC, ISO 8601, taken when the acquisition starts
    status: str
    voltage_v: Optional[float] = None
    frequency_hz: Optional[float] = None
    errors: Tuple[str, ...] = field(default_factory=tuple)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def check_value(name: str, value: float, valid_range: Tuple[float, float]) -> Optional[str]:
    """Return a problem description, or None if the value is plausible."""
    low, high = valid_range
    if not math.isfinite(value):  # float32 decoding can produce NaN or inf
        return f"{name}={value} is not a finite number"
    if not low <= value <= high:
        return f"{name}={value:.6g} outside plausible range [{low}, {high}]"
    return None


def build_measurement(timestamp: str, voltage_v: float, frequency_hz: float,
                      config: Config) -> Measurement:
    v_error = check_value("voltage_v", voltage_v, config.voltage_range_v)
    f_error = check_value("frequency_hz", frequency_hz, config.frequency_range_hz)
    errors = tuple(e for e in (v_error, f_error) if e)
    return Measurement(
        timestamp=timestamp,
        status=STATUS_INVALID if errors else STATUS_OK,
        voltage_v=None if v_error else round(voltage_v, 3),
        frequency_hz=None if f_error else round(frequency_hz, 3),
        errors=errors,
    )


def acquire(sensor: EcoAdaptSensor, config: Config) -> Measurement:
    """Read the sensor once. Never raises for sensor problems: they are
    reported inside the Measurement."""
    timestamp = utc_now_iso()
    try:
        voltage_v, frequency_hz = sensor.read_values()
    except SensorError as e:
        return Measurement(timestamp=timestamp, status=STATUS_READ_ERROR, errors=(str(e),))
    return build_measurement(timestamp, voltage_v, frequency_hz, config)

"""
Messages sent to the backend: one JSON object per WebSocket text frame.

Every message starts with the same envelope:
    type       "device_info" or "measurement"
    schema     version of this message format, so the backend can evolve
    device_id  which bridge sent it (from the config)
    boot_id    random id generated every time the exporter starts
    seq        1, 2, 3... per start of the exporter

seq restarts at 1 after a restart, so (device_id, boot_id, seq) identifies a
message uniquely. With it the backend can detect lost messages (a gap in seq)
and duplicates (the same seq twice).
"""
import json
import uuid

from .acquisition import Measurement
from .sensor import DeviceInfo

SCHEMA_VERSION = 1


class MessageFactory:
    def __init__(self, device_id: str):
        self.device_id = device_id
        self.boot_id = uuid.uuid4().hex
        self._seq = 0

    def device_info(self, info: DeviceInfo, timestamp: str) -> str:
        msg = self._envelope("device_info")
        msg.update(
            timestamp=timestamp,
            software_version=info.software_version,
            modbus_table_version=info.table_version,
            mac_address=info.mac_address,
            circuit_mode=info.circuit_mode,
        )
        return _to_json(msg)

    def measurement(self, m: Measurement) -> str:
        msg = self._envelope("measurement")
        msg.update(
            timestamp=m.timestamp,
            status=m.status,
            voltage_v=m.voltage_v,
            frequency_hz=m.frequency_hz,
            errors=list(m.errors),
        )
        return _to_json(msg)

    def _envelope(self, msg_type: str) -> dict:
        self._seq += 1
        return {
            "type": msg_type,
            "schema": SCHEMA_VERSION,
            "device_id": self.device_id,
            "boot_id": self.boot_id,
            "seq": self._seq,
        }


def _to_json(msg: dict) -> str:
    # allow_nan=False: Python would otherwise write NaN/Infinity, which is not
    # valid JSON and could break the backend parser. Validation already turns
    # those into null, so a ValueError here would reveal a bug.
    return json.dumps(msg, allow_nan=False)

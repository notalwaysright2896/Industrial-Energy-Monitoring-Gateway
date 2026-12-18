"""
Modbus TCP access to an EcoAdapt Power-Elec 6.

This is the only module that talks to the device. It returns plain Python
values (floats, strings) and turns every kind of communication failure into
one exception type, SensorError, so the rest of the program does not need to
know about pymodbus.

pymodbus 2.x reports failures in two different ways, and both are handled:
  - it RAISES an exception (e.g. ConnectionException: cannot connect), or
  - it RETURNS an error object (isError() == True):
      * ModbusIOException: no (valid) answer, e.g. timeout
      * ExceptionResponse: the device answered with a Modbus exception code
"""
import logging
from dataclasses import dataclass
from typing import List, Tuple

from pymodbus.client.sync import ModbusTcpClient
from pymodbus.exceptions import ModbusException
from pymodbus.pdu import ExceptionResponse

from .config import ModbusConfig
from .registers import (
    REG_CIRCUIT_CONFIG,
    REG_FREQUENCY,
    REG_MAC_ADDRESS,
    REG_RMS_VOLTAGE,
    REG_SOFTWARE_VERSION,
    REG_TABLE_VERSION,
    SUPPORTED_TABLE_VERSION,
    WORDS_ENUM,
    WORDS_FLOAT32,
    decode_circuit_mode,
    decode_float32,
    decode_mac_address,
    decode_software_version,
    register_address,
)


log = logging.getLogger(__name__)


class SensorError(Exception):
    """Communication with the sensor failed (unreachable, timeout, Modbus error)."""


@dataclass(frozen=True)
class DeviceInfo:
    software_version: str
    table_version: int
    mac_address: str
    circuit_mode: str  # configuration of the circuit being read

    @property
    def is_supported(self) -> bool:
        return self.table_version == SUPPORTED_TABLE_VERSION


class EcoAdaptSensor:
    def __init__(self, cfg: ModbusConfig, client=None):
        """`client` can be injected for tests; by default a real Modbus TCP
        client is created. It connects automatically on the first request
        and reconnects automatically after close()."""
        self._cfg = cfg
        self._client = client or ModbusTcpClient(cfg.host, port=cfg.port,
                                                 timeout=cfg.timeout_s)
        self._voltage_addr = register_address(REG_RMS_VOLTAGE, cfg.connector,
                                              cfg.channel, WORDS_FLOAT32)
        self._frequency_addr = register_address(REG_FREQUENCY, cfg.connector,
                                                cfg.channel, WORDS_FLOAT32)
        self._circuit_config_addr = register_address(REG_CIRCUIT_CONFIG, cfg.connector,
                                                     cfg.channel, WORDS_ENUM)

    def close(self) -> None:
        self._client.close()

    def read_device_info(self) -> DeviceInfo:
        """Identity and configuration of the device, read once at startup."""
        return DeviceInfo(
            software_version=decode_software_version(self._read(REG_SOFTWARE_VERSION, 1)[0]),
            table_version=self._read(REG_TABLE_VERSION, 1)[0],
            mac_address=decode_mac_address(self._read(REG_MAC_ADDRESS, 3)),
            circuit_mode=decode_circuit_mode(self._read(self._circuit_config_addr, 1)[0]),
        )

    def read_values(self) -> Tuple[float, float]:
        """Return (voltage [V], frequency [Hz]) of the configured channel."""
        voltage = decode_float32(self._read(self._voltage_addr, WORDS_FLOAT32))
        frequency = decode_float32(self._read(self._frequency_addr, WORDS_FLOAT32))
        return voltage, frequency

    def _read(self, address: int, count: int) -> List[int]:
        """Read input registers; raise SensorError on any failure."""
        try:
            rr = self._client.read_input_registers(address, count, unit=self._cfg.unit_id)
        except (ModbusException, OSError) as e:
            self._client.close()  # start from a clean connection next time
            raise SensorError(f"Cannot read register {address}: {e}")
        except Exception as e:
            # Any other exception here comes from inside the third-party Modbus
            # library (e.g. a malformed frame from a misbehaving device). Treat
            # it as a failed reading, with the full traceback in the log,
            # instead of stopping the whole exporter.
            log.exception("Unexpected error from the Modbus library")
            self._client.close()
            raise SensorError(f"Unexpected error reading register {address}: {e!r}")

        if rr.isError():
            if not isinstance(rr, ExceptionResponse):
                # No valid answer (e.g. timeout): the connection may be broken.
                self._client.close()
            raise SensorError(f"Error reading register {address}: {rr}")

        if len(rr.registers) != count:
            raise SensorError(f"Register {address}: expected {count} registers, "
                              f"got {len(rr.registers)}")
        return rr.registers

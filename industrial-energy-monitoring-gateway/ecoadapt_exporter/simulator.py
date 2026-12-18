"""
Power-Elec 6 simulator: a Modbus TCP server that answers like the real sensor.

It is loaded with the synthetic register responses from synthetic test vectors, so the
exporter can be run end to end without hardware. It also helps in the field:
a technician can test the bridge -> backend path before the sensor is wired.

Usage:
    python -m ecoadapt_exporter.simulator                  # 127.0.0.1:5020
    python -m ecoadapt_exporter.simulator --vary           # values change over time
    python -m ecoadapt_exporter.simulator --swap-words     # wrong word order (garbage)

Port 5020 instead of 502: ports below 1024 need root privileges.
Stop it with Ctrl+C to simulate an unreachable sensor.
"""
import argparse
import logging
import random
import threading
import time

from pymodbus.datastore import (
    ModbusSequentialDataBlock,
    ModbusServerContext,
    ModbusSlaveContext,
)
from pymodbus.server.sync import ModbusTcpServer

from .registers import (
    REG_CIRCUIT_CONFIG,
    REG_FREQUENCY,
    REG_RMS_VOLTAGE,
    encode_float32,
)

log = logging.getLogger("simulator")

# Real responses printed at the end of exporter-ecoadapt.py: {start: registers}
SAMPLE_BLOCKS = {
    0: [514],  # software version 2.2
    1: [2],  # Modbus table version 2
    2: [30, 44285, 17639],  # MAC 00:1E:AC:FD:44:E7
    244: [0] * 12,  # power factor
    352: [49709, 17262, 20887, 15905, 45177, 15748, 0, 0, 0, 0, 0, 0],  # RMS voltage
    388: [34030, 17262, 13400, 15907, 22707, 15748, 0, 0, 0, 0, 0, 0],  # voltage 1-min avg
    424: [54339, 16973, 54339, 16973, 43051, 16949, 0, 0, 0, 0, 0, 0],  # frequency
}
# Not in the sample output: assumption, connector 1 channel 1 = single phase (1)
ASSUMED_CIRCUIT_MODE = {REG_CIRCUIT_CONFIG: [1]}

NUM_REGISTERS = 460  # covers the whole map up to the frequency range (424..459)
INPUT_REGISTERS = 4  # pymodbus "fx" code for input registers


def build_context(swap_words: bool = False) -> ModbusServerContext:
    registers = [0] * NUM_REGISTERS
    for start, values in {**SAMPLE_BLOCKS, **ASSUMED_CIRCUIT_MODE}.items():
        registers[start:start + len(values)] = values

    if swap_words:  # simulate a device/firmware using the other word order
        for start in (REG_RMS_VOLTAGE, REG_FREQUENCY):
            low, high = registers[start:start + 2]
            registers[start:start + 2] = [high, low]

    # zero_mode=True: request address N reads index N of the block.
    # With the default (False), pymodbus 2.x shifts every address by one,
    # the classic "register 1 vs address 0" off-by-one.
    store = ModbusSlaveContext(ir=ModbusSequentialDataBlock(0, registers), zero_mode=True)
    return ModbusServerContext(slaves=store, single=True)  # single: unit ID ignored, like the PE6


def _vary_values(context: ModbusServerContext, stop: threading.Event) -> None:
    """Make connector 1 / channel 1 change a little every second."""
    while not stop.wait(1.0):
        voltage = 230.0 + random.uniform(-3.0, 3.0)
        frequency = 50.0 + random.uniform(-0.05, 0.05)
        context[0].setValues(INPUT_REGISTERS, REG_RMS_VOLTAGE, encode_float32(voltage))
        context[0].setValues(INPUT_REGISTERS, REG_FREQUENCY, encode_float32(frequency))


def create_server(host: str, port: int, swap_words: bool = False) -> ModbusTcpServer:
    """Create (not start) the server. Port 0 = pick a free port (used by tests)."""
    return ModbusTcpServer(build_context(swap_words), address=(host, port),
                           allow_reuse_address=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=5020)
    parser.add_argument("--vary", action="store_true", help="vary voltage/frequency over time")
    parser.add_argument("--swap-words", action="store_true",
                        help="store float32 values with the wrong word order")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    server = create_server(args.host, args.port, args.swap_words)
    stop = threading.Event()
    if args.vary:
        threading.Thread(target=_vary_values, args=(server.context, stop), daemon=True).start()

    log.info("Power-Elec 6 simulator on %s:%d (vary=%s, swap_words=%s)",
             args.host, args.port, args.vary, args.swap_words)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        log.info("Stopping simulator")
    finally:
        stop.set()
        server.server_close()


if __name__ == "__main__":
    main()

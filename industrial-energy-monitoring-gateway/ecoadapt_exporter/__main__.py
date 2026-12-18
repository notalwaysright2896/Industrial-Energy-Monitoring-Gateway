"""
Entry point:  python -m ecoadapt_exporter --config config.json
"""
import argparse
import asyncio
import logging
import signal
import sys

from .app import Exporter, UnsupportedDevice
from .config import ConfigError, load_config
from .sensor import EcoAdaptSensor
from .transport import WebSocketTransport

log = logging.getLogger("ecoadapt_exporter")

# Exit codes. 1 is what Python returns for an unexpected crash (uncaught
# exception), which systemd SHOULD restart. 2 is argparse's "bad command line".
# 3 and 4 are permanent problems a restart cannot fix: the systemd unit lists
# 2, 3 and 4 in RestartPreventExitStatus.
EXIT_OK = 0
EXIT_CONFIG_ERROR = 3
EXIT_UNSUPPORTED_DEVICE = 4


def main() -> int:
    parser = argparse.ArgumentParser(description="EcoAdapt Power-Elec 6 -> WebSocket exporter")
    parser.add_argument("--config", default="config.json", help="path to the JSON config file")
    parser.add_argument("--debug", action="store_true", help="verbose logging")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    )
    # The websockets library logs every frame at DEBUG level: keep it quieter.
    logging.getLogger("websockets").setLevel(logging.INFO)
    # pymodbus logs its own ERROR line for every failed connection attempt;
    # the same information is already in our SensorError messages.
    logging.getLogger("pymodbus").setLevel(logging.CRITICAL)

    try:
        config = load_config(args.config)
    except ConfigError as e:
        log.error("%s", e)
        return EXIT_CONFIG_ERROR

    exporter = Exporter(config, EcoAdaptSensor(config.modbus),
                        WebSocketTransport(config.server))
    try:
        asyncio.run(_run(exporter))
    except UnsupportedDevice as e:
        log.critical("%s", e)
        return EXIT_UNSUPPORTED_DEVICE
    return EXIT_OK


async def _run(exporter: Exporter) -> None:
    # Ctrl+C (SIGINT) and SIGTERM (sent by systemd on stop/restart, e.g.
    # during a deploy) both trigger a graceful stop that flushes the buffer.
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, exporter.stop)
        except NotImplementedError:  # not available on Windows
            pass
    await exporter.run()


if __name__ == "__main__":
    sys.exit(main())

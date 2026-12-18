"""Startup/shutdown edge cases of the Exporter and the process exit codes."""
import asyncio
import json
import subprocess
import sys
import threading
import time

from ecoadapt_exporter.app import Exporter
from ecoadapt_exporter.transport import WebSocketTransport

from .helpers import make_config


class SlowSensor:
    """Sensor whose read takes 0.5 s; records the order of calls/threads."""

    def __init__(self):
        self.events = []
        self.lock = threading.Lock()

    def _log(self, event):
        with self.lock:
            self.events.append((event, threading.current_thread().name))

    def read_device_info(self):
        from ecoadapt_exporter.sensor import DeviceInfo
        return DeviceInfo("2.2", 2, "00:1E:AC:FD:44:E7", "single phase")

    def read_values(self):
        self._log("read_start")
        time.sleep(0.5)
        self._log("read_end")
        return 230.0, 50.0

    def close(self):
        self._log("close")


def test_close_waits_for_the_in_flight_read():
    """Stopping while a (blocking) Modbus read is running must not close the
    client under it: close() runs after the read, in the same thread."""
    sensor = SlowSensor()
    config = make_config(1, 1)  # backend unreachable: irrelevant here
    exporter = Exporter(config, sensor, WebSocketTransport(config.server))

    async def scenario():
        task = asyncio.ensure_future(exporter.run())
        await asyncio.sleep(0.2)  # the first read is in progress
        exporter.stop()
        await task

    asyncio.run(scenario())
    names = [e for e, _ in sensor.events]
    assert names.index("close") > names.index("read_end")
    assert len({thread for _, thread in sensor.events}) == 1, "one sensor thread"


def test_stop_before_run_is_not_lost():
    """A SIGTERM arriving during startup (before run() created its Event)."""
    sensor = SlowSensor()
    config = make_config(1, 1)
    exporter = Exporter(config, sensor, WebSocketTransport(config.server))
    exporter.stop()
    asyncio.run(asyncio.wait_for(exporter.run(), timeout=5))  # returns promptly


def run_main(*args):
    return subprocess.run([sys.executable, "-m", "ecoadapt_exporter", *args],
                          capture_output=True, text=True, timeout=30)


def test_exit_code_for_invalid_config(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"device_id": "x"}))
    result = run_main("--config", str(bad))
    assert result.returncode == 3, result.stderr
    assert "Missing key" in result.stderr


def test_exit_code_for_missing_config():
    assert run_main("--config", "does-not-exist.json").returncode == 3


def test_exit_code_for_bad_command_line():
    assert run_main("--no-such-option").returncode == 2


def test_worker_task_ending_without_error_is_a_crash_not_a_stop():
    """If a worker task ever returns normally (a bug), the exporter must fail
    loudly (RuntimeError -> exit code 1 -> systemd restart), not report a
    clean stop."""
    import pytest

    sensor = SlowSensor()
    config = make_config(1, 1)
    exporter = Exporter(config, sensor, WebSocketTransport(config.server))

    async def reader_that_returns():
        return  # simulates a future bug: the reader loop exits

    exporter._reader = reader_that_returns
    with pytest.raises(RuntimeError, match="reader task ended unexpectedly"):
        asyncio.run(asyncio.wait_for(exporter.run(), timeout=5))
    assert ("close", "modbus_0") in sensor.events  # cleanup still ran


def test_no_values_are_sent_before_the_device_is_verified():
    """Device info fails once (transient) while value reads work, and the
    device turns out to be unsupported: no 'ok' value may ever be sent."""
    import pytest
    from ecoadapt_exporter.app import UnsupportedDevice
    from ecoadapt_exporter.sensor import DeviceInfo, SensorError
    from .helpers import RecordingBackend

    class FlakyUnsupportedSensor:
        calls = 0

        def read_device_info(self):
            FlakyUnsupportedSensor.calls += 1
            if FlakyUnsupportedSensor.calls == 1:
                raise SensorError("transient timeout")
            return DeviceInfo("1.6", 1, "00:00:00:00:00:00", "single phase")  # table v1

        def read_values(self):
            return 230.0, 50.0

        def close(self):
            pass

    async def scenario():
        backend = RecordingBackend()
        await backend.start()
        config = make_config(1, backend.port, period_s=0.2)
        exporter = Exporter(config, FlakyUnsupportedSensor(), WebSocketTransport(config.server))
        with pytest.raises(UnsupportedDevice):
            await asyncio.wait_for(exporter.run(), timeout=5)
        await asyncio.sleep(0.2)
        await backend.stop()
        return backend

    backend = asyncio.run(scenario())
    statuses = [m["status"] for m in backend.of_type("measurement")]
    assert "ok" not in statuses
    assert statuses == ["read_error"]  # the first cycle reported why

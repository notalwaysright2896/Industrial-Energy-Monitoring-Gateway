"""
End to end: simulator (Modbus TCP) -> Exporter -> WebSocket backend, all real
sockets on localhost. pytest runs plain functions, so each test drives its
own event loop with asyncio.run().
"""
import asyncio

import pytest

from ecoadapt_exporter.app import Exporter
from ecoadapt_exporter.config import ServerConfig
from ecoadapt_exporter.sensor import EcoAdaptSensor
from ecoadapt_exporter.transport import TransportError, WebSocketTransport

from .helpers import RecordingBackend, SimulatorThread, make_config, run_for


def test_measurements_reach_the_backend():
    async def scenario():
        sim = SimulatorThread()
        backend = RecordingBackend()
        await backend.start()
        config = make_config(sim.port, backend.port, period_s=0.2)
        exporter = Exporter(config, EcoAdaptSensor(config.modbus),
                            WebSocketTransport(config.server))
        await run_for(exporter, 1.1)
        await backend.stop()
        sim.stop()
        return backend

    backend = asyncio.run(scenario())

    # First the device info, then periodic measurements
    assert backend.messages[0]["type"] == "device_info"
    assert backend.messages[0]["mac_address"] == "00:1E:AC:FD:44:E7"
    measurements = backend.of_type("measurement")
    assert len(measurements) >= 4  # ~1.1 s / 0.2 s
    assert all(m["status"] == "ok" for m in measurements)
    assert measurements[0]["voltage_v"] == pytest.approx(238.76, abs=0.01)
    # No gaps: seq is consecutive across all messages
    seqs = [m["seq"] for m in backend.messages]
    assert seqs == list(range(1, len(seqs) + 1))


def test_sensor_unplugged_is_reported_not_silent():
    async def scenario():
        # Reserve a port where nothing listens: the sensor is unreachable
        sim = SimulatorThread()
        sim.stop()
        backend = RecordingBackend()
        await backend.start()
        config = make_config(sim.port, backend.port, period_s=0.2)
        exporter = Exporter(config, EcoAdaptSensor(config.modbus),
                            WebSocketTransport(config.server))
        await run_for(exporter, 0.7)
        await backend.stop()
        return backend

    backend = asyncio.run(scenario())
    measurements = backend.of_type("measurement")
    assert measurements, "the backend must keep receiving messages"
    assert all(m["status"] == "read_error" for m in measurements)
    assert not backend.of_type("device_info")  # not available yet


def test_wrong_subprotocol_is_refused():
    async def scenario():
        backend = RecordingBackend()
        await backend.start()
        transport = WebSocketTransport(ServerConfig(
            url=f"ws://127.0.0.1:{backend.port}", subprotocol="other.v9",
            reconnect_min_s=1.0, reconnect_max_s=1.0))
        try:
            with pytest.raises(TransportError):
                await transport.connect()
        finally:
            await backend.stop()

    asyncio.run(scenario())

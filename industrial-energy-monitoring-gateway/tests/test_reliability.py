"""
Field-reliability scenarios, end to end over real sockets:
backend outage, long outage with a full buffer, graceful stop.
"""
import asyncio

from ecoadapt_exporter.app import Exporter
from ecoadapt_exporter.sensor import EcoAdaptSensor
from ecoadapt_exporter.transport import WebSocketTransport

from .helpers import RecordingBackend, SimulatorThread, make_config


def new_exporter(config):
    return Exporter(config, EcoAdaptSensor(config.modbus), WebSocketTransport(config.server))


def test_backend_outage_loses_nothing():
    """Backend goes down for ~1 s and comes back on the same port: every
    message produced meanwhile is buffered and delivered, with no gap in seq."""
    async def scenario():
        sim = SimulatorThread()
        backend = RecordingBackend()
        await backend.start()
        port = backend.port
        config = make_config(sim.port, port, period_s=0.1)
        exporter = new_exporter(config)
        task = asyncio.ensure_future(exporter.run())

        await asyncio.sleep(0.5)
        await backend.stop()                      # backend down
        received_before_outage = len(backend.messages)
        await asyncio.sleep(1.0)
        await backend.start(port)                 # backend back, same port
        await asyncio.sleep(1.5)

        exporter.stop()
        await task
        sim.stop()
        await backend.stop()
        return backend, received_before_outage, exporter

    backend, before, exporter = asyncio.run(scenario())
    assert backend.messages, "messages must arrive after the outage"
    assert len(backend.messages) > before
    seqs = [m["seq"] for m in backend.messages]
    assert seqs == list(range(1, len(seqs) + 1)), "no gaps and no duplicates"
    assert exporter.dropped_messages == 0


def test_long_outage_keeps_newest_data_and_reports_the_gap():
    """Buffer of 5 messages, backend unreachable: the oldest messages are
    dropped, the newest are delivered, and the loss is visible as a seq gap."""
    async def scenario():
        sim = SimulatorThread()
        backend = RecordingBackend()
        await backend.start()
        port = backend.port
        await backend.stop()                      # backend down from the start

        config = make_config(sim.port, port, period_s=0.05, buffer_max_messages=5)
        exporter = new_exporter(config)
        task = asyncio.ensure_future(exporter.run())
        await asyncio.sleep(1.0)                  # ~20 readings, buffer holds 5
        await backend.start(port)
        await asyncio.sleep(1.0)
        exporter.stop()
        await task
        sim.stop()
        await backend.stop()
        return backend, exporter

    backend, exporter = asyncio.run(scenario())
    assert exporter.dropped_messages > 0
    seqs = [m["seq"] for m in backend.messages]
    assert seqs[0] > 1, "oldest messages were dropped: the backend sees a gap"
    assert seqs == sorted(seqs)


def test_graceful_stop_flushes_the_buffer():
    """A stop request (Ctrl+C / SIGTERM) delivers what is buffered first."""
    async def scenario():
        sim = SimulatorThread()
        backend = RecordingBackend()
        await backend.start()
        config = make_config(sim.port, backend.port, period_s=0.1)
        exporter = new_exporter(config)
        task = asyncio.ensure_future(exporter.run())
        await asyncio.sleep(0.55)
        exporter.stop()
        await task
        sim.stop()
        await backend.stop()
        return backend

    backend = asyncio.run(scenario())
    seqs = [m["seq"] for m in backend.messages]
    # everything produced (device info + ~6 readings) arrived, in order
    assert len(seqs) >= 6
    assert seqs == list(range(1, len(seqs) + 1))

"""Shared helpers for the end-to-end tests: a simulator and a recording
WebSocket backend, both on free localhost ports."""
import asyncio
import dataclasses
import json
import threading

import websockets

from ecoadapt_exporter.config import load_config
from ecoadapt_exporter.simulator import create_server

SUBPROTOCOL = "industrial.energy.telemetry.v1"


class SimulatorThread:
    def __init__(self, port=0, swap_words=False):
        self.server = create_server("127.0.0.1", port, swap_words=swap_words)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


class RecordingBackend:
    """Minimal WebSocket server that stores every received message."""

    def __init__(self):
        self.messages = []
        self.port = None
        self._server = None

    async def start(self, port=0):
        async def handler(ws, path=None):
            async for text in ws:
                self.messages.append(json.loads(text))

        self._server = await websockets.serve(handler, "127.0.0.1", port,
                                              subprotocols=[SUBPROTOCOL])
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self):
        self._server.close()
        await self._server.wait_closed()

    def of_type(self, msg_type):
        return [m for m in self.messages if m["type"] == msg_type]


def make_config(modbus_port, backend_port, period_s=0.2, **overrides):
    base = load_config("config.json")
    return dataclasses.replace(
        base,
        period_s=period_s,
        modbus=dataclasses.replace(base.modbus, host="127.0.0.1", port=modbus_port,
                                   timeout_s=0.1),
        server=dataclasses.replace(base.server, url=f"ws://127.0.0.1:{backend_port}",
                                   reconnect_min_s=0.1, reconnect_max_s=0.5),
        **overrides,
    )


async def run_for(exporter, seconds):
    """Run the exporter for a while, then stop it like Ctrl+C/SIGTERM would."""
    task = asyncio.ensure_future(exporter.run())
    await asyncio.sleep(seconds)
    exporter.stop()
    await task

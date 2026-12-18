"""
WebSocket connection to the backend.

Like sensor.py for Modbus, this is the only module that knows the WebSocket
library, and every failure becomes one exception type: TransportError.

Library: `websockets` 10.4 (last versions supporting Python 3.7 are 10.x/11.x;
pure Python, no extra dependencies).
"""
import asyncio
import logging
from typing import Optional

import websockets
from websockets.exceptions import WebSocketException

from .config import ServerConfig

log = logging.getLogger(__name__)

OPEN_TIMEOUT_S = 10.0  # max time for TCP connect + WebSocket handshake
# Heartbeat: a ping every 20 s; no pong within 20 s -> the connection is
# considered dead. Without it, a silently broken link (cable pulled, NAT
# timeout) can go unnoticed by TCP for minutes.
PING_INTERVAL_S = 20.0
PING_TIMEOUT_S = 20.0
# Max time for the closing handshake. The library default (10 s) would delay
# every reconnection and the graceful stop when the link is already dead.
CLOSE_TIMEOUT_S = 2.0


class TransportError(Exception):
    """Cannot connect to, or send to, the backend."""


class WebSocketTransport:
    def __init__(self, cfg: ServerConfig):
        self._cfg = cfg
        self._ws = None  # type: Optional[websockets.WebSocketClientProtocol]

    @property
    def connected(self) -> bool:
        return self._ws is not None and self._ws.open

    async def connect(self) -> None:
        try:
            self._ws = await websockets.connect(
                self._cfg.url,
                subprotocols=[self._cfg.subprotocol],
                open_timeout=OPEN_TIMEOUT_S,
                ping_interval=PING_INTERVAL_S,
                ping_timeout=PING_TIMEOUT_S,
                close_timeout=CLOSE_TIMEOUT_S,
            )
        except (OSError, asyncio.TimeoutError, WebSocketException) as e:
            self._ws = None
            raise TransportError(f"Cannot connect to {self._cfg.url}: {e!r}")

        # The subprotocol is the version check between bridge and backend:
        # never send data to a server that did not accept our message format.
        if self._ws.subprotocol != self._cfg.subprotocol:
            await self.close()
            raise TransportError(f"Server did not accept subprotocol "
                                 f"'{self._cfg.subprotocol}'")

    async def send(self, text: str) -> None:
        """Hand a message to the connection. Note: when this returns, the
        message is in the local send buffer, not confirmed by the server."""
        if not self.connected:
            raise TransportError("Not connected")
        try:
            await self._ws.send(text)
        except WebSocketException as e:  # includes ConnectionClosed
            self._ws = None
            raise TransportError(f"Send failed: {e!r}")

    async def close(self) -> None:
        if self._ws is not None:
            ws, self._ws = self._ws, None
            try:
                await ws.close()
            except asyncio.CancelledError:
                # Python 3.7: CancelledError is a subclass of Exception (3.8+
                # changed that), so without this line the "except Exception"
                # below would swallow a cancellation and the shutdown could hang.
                raise
            except Exception as e:  # closing a broken connection may fail; nothing to do
                log.debug("Error while closing WebSocket: %r", e)

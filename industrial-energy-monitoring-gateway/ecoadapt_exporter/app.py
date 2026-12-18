"""
The exporter: two asyncio tasks connected by a bounded queue.

    reader task                         sender task
    every period_s:                     connect to the backend
      read sensor (in a thread)         take a message from the queue
      validate, timestamp               send it
      -> queue (JSON messages)  ----->  on failure: keep the message,
                                        reconnect with backoff + jitter

The tasks are decoupled: a slow or offline backend never delays the sensor
readings, and a slow sensor never blocks the connection (heartbeats keep
running). Same producer/consumer pattern as two FreeRTOS tasks and a queue.

Delivery guarantees (what can still be lost) are documented in the README:
a message counts as sent once it is handed to the WebSocket connection; true
end-to-end delivery needs acknowledgements from the backend.
"""
import asyncio
import logging
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

from .acquisition import STATUS_READ_ERROR, Measurement, acquire, utc_now_iso
from .backoff import Backoff
from .config import Config
from .protocol import MessageFactory
from .sensor import DeviceInfo, EcoAdaptSensor, SensorError
from .transport import TransportError, WebSocketTransport

log = logging.getLogger(__name__)

# On a requested stop (Ctrl+C, SIGTERM from systemd during a deploy), give the
# sender this long to deliver what is still buffered before closing.
FLUSH_TIMEOUT_S = 3.0


class UnsupportedDevice(Exception):
    """The sensor uses a Modbus table version this exporter cannot decode."""


class Exporter:
    def __init__(self, config: Config, sensor: EcoAdaptSensor,
                 transport: WebSocketTransport):
        self._config = config
        self._sensor = sensor
        self._transport = transport
        self._messages = MessageFactory(config.device_id)
        self._device_info = None  # type: Optional[DeviceInfo]
        # Created in run(): on Python 3.7-3.9, asyncio objects created outside
        # the running event loop are bound to another loop and fail at runtime.
        self._queue = None  # type: Optional[asyncio.Queue]
        self._stop_requested = None  # type: Optional[asyncio.Event]
        # Message taken from the queue but not yet sent successfully. It
        # survives reconnections, so a failed send never loses it.
        self._pending = None  # type: Optional[str]
        self._stop_early = False  # stop() called before run() created the Event
        # ONE dedicated worker thread owns the (blocking, not thread-safe)
        # Modbus client: calls never overlap, and close() at shutdown queues
        # behind an in-flight read instead of closing the socket under it.
        self._sensor_thread = ThreadPoolExecutor(max_workers=1,
                                                 thread_name_prefix="modbus")
        self.dropped_messages = 0

    def stop(self) -> None:
        """Request a graceful stop (safe to call from a signal handler)."""
        if self._stop_requested is not None:
            self._stop_requested.set()
        else:
            self._stop_early = True

    async def run(self) -> None:
        self._queue = asyncio.Queue(maxsize=self._config.buffer_max_messages)
        self._stop_requested = asyncio.Event()
        if self._stop_early:
            self._stop_requested.set()
        log.info("Exporter starting: device_id=%s boot_id=%s",
                 self._config.device_id, self._messages.boot_id)

        reader = asyncio.ensure_future(self._reader())
        sender = asyncio.ensure_future(self._sender())
        stop_waiter = asyncio.ensure_future(self._stop_requested.wait())
        workers = {reader: "reader", sender: "sender"}
        try:
            # Recoverable errors are handled inside each task, and the worker
            # tasks loop forever. So the only legitimate reason to get past
            # this wait is a stop request; anything else is fatal.
            done, _ = await asyncio.wait({reader, sender, stop_waiter},
                                         return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                if task is stop_waiter:
                    continue
                task.result()  # re-raises the fatal error: no silent deaths
                # A worker returned without an error: that is a bug (like a
                # FreeRTOS task returning from its function). Treat it as a
                # crash (exit code 1, restarted by systemd), never as a stop.
                raise RuntimeError(f"The {workers[task]} task ended unexpectedly")
            log.info("Stop requested: no more readings, flushing buffer")
            reader.cancel()
            await self._flush(FLUSH_TIMEOUT_S)
        finally:
            for task in (reader, sender, stop_waiter):
                task.cancel()
            await asyncio.gather(reader, sender, stop_waiter, return_exceptions=True)
            # Runs after any in-flight read (same single worker thread).
            await asyncio.get_running_loop().run_in_executor(self._sensor_thread,
                                                             self._sensor.close)
            self._sensor_thread.shutdown(wait=False)
            await self._transport.close()
            unsent = self._queue.qsize() + (self._pending is not None)
            if unsent:
                log.warning("Stopped with %d unsent message(s)", unsent)
            log.info("Exporter stopped")

    async def _flush(self, timeout_s: float) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout_s
        while (not self._queue.empty() or self._pending is not None) \
                and loop.time() < deadline:
            await asyncio.sleep(0.05)

    # ---------------------------------------------------------------- reader

    async def _reader(self) -> None:
        loop = asyncio.get_running_loop()
        period = self._config.period_s
        next_time = loop.time()  # monotonic clock, like an RTOS tick counter

        while True:
            info_error = None
            if self._device_info is None:
                info_error = await self._try_read_device_info(loop)

            if self._device_info is None:
                # Never send values before the register map is verified for
                # this device (Modbus table version): report why instead.
                m = Measurement(timestamp=utc_now_iso(), status=STATUS_READ_ERROR,
                                errors=(f"Device not verified yet: {info_error}",))
            else:
                # The pymodbus client blocks (up to the Modbus timeout): run it
                # in the sensor's worker thread so the event loop stays responsive.
                m = await loop.run_in_executor(self._sensor_thread, acquire,
                                               self._sensor, self._config)
            log.info("Measurement: status=%s voltage_v=%s frequency_hz=%s %s",
                     m.status, m.voltage_v, m.frequency_hz, list(m.errors) or "")
            self._enqueue(self._messages.measurement(m))

            # Fixed-rate scheduling (like vTaskDelayUntil): sleep until the
            # next absolute deadline, so the reading time does not add drift.
            next_time += period
            delay = next_time - loop.time()
            if delay < 0:
                log.warning("Acquisition overran the period by %.2f s; resynchronising", -delay)
                next_time = loop.time()
                delay = 0
            await asyncio.sleep(delay)

    async def _try_read_device_info(self, loop) -> Optional[str]:
        """Read and check the device identity. Returns None on success, or
        the error text if the sensor could not be read (retried next cycle).
        Raises UnsupportedDevice for a register map this exporter can't decode."""
        try:
            info = await loop.run_in_executor(self._sensor_thread,
                                              self._sensor.read_device_info)
        except SensorError as e:
            log.warning("Cannot read device info yet (will retry): %s", e)
            return str(e)
        if not info.is_supported:
            raise UnsupportedDevice(
                f"Modbus table version {info.table_version} is not supported; "
                "refusing to send possibly wrongly decoded data")
        log.info("Sensor: software %s, Modbus table v%d, MAC %s, circuit mode: %s",
                 info.software_version, info.table_version, info.mac_address,
                 info.circuit_mode)
        self._device_info = info
        self._enqueue(self._messages.device_info(info, utc_now_iso()))
        return None

    def _enqueue(self, message: str) -> None:
        """Bounded buffer: when full, drop the OLDEST message, so the newest
        data is kept and memory use is capped during long outages. The
        backend sees the loss as a gap in seq."""
        if self._queue.full():
            self._queue.get_nowait()
            self.dropped_messages += 1
            log.warning("Buffer full (%d): dropped oldest message (total dropped: %d)",
                        self._queue.maxsize, self.dropped_messages)
        self._queue.put_nowait(message)

    # ---------------------------------------------------------------- sender

    async def _sender(self) -> None:
        backoff = Backoff(self._config.server.reconnect_min_s,
                          self._config.server.reconnect_max_s)
        while True:
            try:
                await self._transport.connect()
                log.info("Connected to %s (buffered: %d)", self._config.server.url,
                         self._queue.qsize() + (self._pending is not None))
                while True:
                    if self._pending is None:
                        self._pending = await self._queue.get()
                    await self._transport.send(self._pending)
                    self._pending = None  # only after a successful send
                    # Reset only after a successful send, not after connect:
                    # a server that accepts and immediately drops connections
                    # must not cause a tight reconnect loop.
                    backoff.reset()
            except TransportError as e:
                delay = backoff.next_delay()
                log.warning("%s; reconnecting in %.1f s (buffered: %d)", e, delay,
                            self._queue.qsize() + (self._pending is not None))
                await self._transport.close()
                await asyncio.sleep(delay)

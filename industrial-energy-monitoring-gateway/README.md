# Industrial Energy Monitoring Gateway

A Python-based industrial telemetry gateway that acquires electrical measurements over Modbus TCP, validates and timestamps readings, buffers telemetry, and forwards messages to a backend over WebSocket.

The implementation focuses on resilient data acquisition and delivery in environments where field devices and network connectivity may be unreliable.

## Key capabilities

- Modbus TCP acquisition using a dedicated worker thread so blocking device I/O does not stall the asyncio event loop.
- Separation of acquisition, decoding, validation, message formatting, and transport layers.
- Producer-consumer architecture using a bounded queue.
- WebSocket transport with heartbeat monitoring and reconnect handling.
- Exponential backoff with jitter.
- Pending-message retention across failed sends and bounded-memory behaviour during extended outages.
- Explicit measurement status reporting (`ok`, `invalid`, `read_error`).
- Graceful shutdown with queue flushing.
- Config validation and automated unit, integration, reliability, and end-to-end tests.
- Modbus TCP simulator for development and hardware-independent testing.

## Architecture

```text
 Modbus TCP device / simulator
             |
             v
      Device adapter
             |
             v
   Acquisition + validation
             |
             v
       Bounded queue
             |
             v
     WebSocket transport
             |
             v
       Backend service
```

The reader and sender run as independent asynchronous tasks. A slow or unavailable backend does not block device polling. The Modbus client runs in a single dedicated worker thread to prevent blocking the event loop and overlapping operations on the same client.

## Repository layout

```text
industrial-energy-monitoring-gateway/
├── ecoadapt_exporter/       # Modbus adapter, acquisition, protocol and transport
├── tests/                   # Unit, integration and end-to-end tests
├── dev/                     # Local WebSocket backend for testing
├── deploy/                  # Example systemd unit and deployment helper
├── tools/                   # Register decoding exploration utility
├── config.dev.json          # Local simulator configuration
├── config.json              # Example deployment configuration (edit before use)
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

## Quick start

Requires Python 3.7+ (the dependency versions are pinned for compatibility).

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
```

Run the local WebSocket backend:

```bash
python dev/server.py
```

In a second terminal, start the Modbus TCP simulator:

```bash
python -m ecoadapt_exporter.simulator --vary
```

In a third terminal, start the gateway:

```bash
python -m ecoadapt_exporter --config config.dev.json
```

Run the test suite:

```bash
python -m pytest
```

## Reliability behaviour

| Condition | Behaviour |
|---|---|
| Invalid configuration | Startup is rejected with a description of the invalid fields. |
| Device unavailable | A `read_error` measurement is generated; acquisition retries on the next cycle. |
| Invalid measurement | The invalid value is represented as `null` and diagnostic context is retained. |
| Backend unavailable | Readings continue to be acquired and buffered up to the configured limit. |
| Connection failure | Reconnection uses exponential backoff with jitter. |
| Send failure | The pending message is retained and retried after reconnection. |
| Buffer capacity reached | Oldest messages are discarded to cap memory use; sequence gaps expose the loss. |
| SIGINT / SIGTERM | Acquisition stops, queued messages are flushed within a bounded time, and connections are closed cleanly. |

## Configuration

`config.dev.json` targets the local simulator and development backend. `config.json` is an example deployment configuration and must be edited for the target device, network, and backend before use. Do not commit credentials, private endpoints, or site-specific configuration.

The register decoder currently implements a specific Modbus register profile. It is not a universal Modbus energy-meter driver; adapt the register profile and validation limits for other devices.

## Validation status and scope

The repository includes automated tests and a local simulator for software-level validation. These tests do not replace commissioning against the intended physical meter, verification of its register map, electrical measurements, or end-to-end validation in a production network.

The deployment files are examples and must be reviewed before use on a real gateway.

## Technologies

Python · asyncio · Modbus TCP · WebSocket · Producer-consumer queues · Fault handling · Exponential backoff · Linux systemd · pytest

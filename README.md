# Industrial Energy Monitoring Gateway

An industrial IoT gateway developed in Python to acquire electrical measurements from an energy meter over Modbus TCP and transmit telemetry to a backend server through WebSockets.

The project focuses on reliable data acquisition, asynchronous communication, fault handling, and maintainable software architecture.

## Overview

The gateway periodically reads electrical measurements, processes the acquired data, and forwards telemetry to a remote backend.

The application uses an asynchronous producer-consumer architecture to decouple data acquisition from network transmission. This allows the acquisition process to continue independently of temporary network interruptions.

## Architecture

The system is organized into independent components:

- **Data Acquisition:** Reads electrical measurements from the energy meter using Modbus TCP.
- **Data Processing:** Validates measurements and generates timestamped telemetry messages.
- **Message Buffer:** Uses a bounded asynchronous queue to decouple acquisition and transmission.
- **Transport Layer:** Sends telemetry to the backend using WebSockets.
- **Reliability Management:** Handles communication failures, reconnection attempts, and graceful shutdown.

### Data Flow

```text
      Energy Meter
           |
           | Modbus TCP
           v
    Data Acquisition
           |
           v
    Data Validation
           |
           v
    Async Message Queue
           |
           v
    WebSocket Transport
           |
           v
      Backend Server
```

## Key Features

### Data Acquisition
- Modbus TCP communication.
- Periodic acquisition of electrical measurements.
- Dedicated worker thread for blocking Modbus operations.
- Measurement validation and error reporting.
- UTC timestamps.

### Asynchronous Architecture
- Independent acquisition and transmission tasks.
- Producer-consumer pattern.
- Bounded message queue.
- Decoupled data acquisition and network communication.

### Communication Reliability
- WebSocket-based telemetry transmission.
- Automatic reconnection.
- Exponential backoff with jitter.
- Heartbeat handling.
- Pending-message retention during transmission failures.
- Configurable buffering and overflow policy.

### Error Handling
- Distinguishes successful readings, invalid measurements, and acquisition errors.
- Handles communication interruptions.
- Graceful application shutdown.
- Attempts to flush buffered telemetry during shutdown.

### Development and Testing
- Local Modbus TCP simulator.
- Local WebSocket backend.
- Unit tests.
- Integration tests.
- Reliability and end-to-end test coverage.

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Application development |
| asyncio | Asynchronous execution |
| pymodbus | Modbus TCP communication |
| WebSockets | Backend communication |
| JSON | Telemetry serialization |
| pytest | Automated testing |
| systemd | Linux service management |

## Project Structure

```text
industrial-energy-monitoring-gateway/
│
├── ecoadapt_exporter/
│   ├── acquisition/
│   ├── sensor/
│   ├── registers/
│   ├── protocol/
│   ├── transport/
│   ├── simulator/
│   ├── config/
│   ├── backoff/
│   └── app.py
│
├── tests/
│   ├── unit/
│   ├── integration/
│   ├── reliability/
│   └── e2e/
│
├── dev/
│   └── server.py
│
├── deploy/
│   ├── industrial-energy-gateway.service
│   └── deploy.sh
│
├── tools/
│   └── explore_registers.py
│
├── config.json
├── config.dev.json
├── requirements.txt
└── README.md
```

## Getting Started

### Requirements

- Python 3.10+
- pip
- A Modbus TCP energy meter or the included simulator

### Installation

Clone the repository:

```bash
git clone <repository-url>
cd industrial-energy-monitoring-gateway
```

Create a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
pip install -r requirements.txt
```

### Configuration

Configure the application using `config.json`.

The configuration includes the Modbus TCP connection parameters, device identification, acquisition interval, WebSocket backend address, and buffering settings.

For local development, use `config.dev.json`.

### Running the Application

Start the local development backend:

```bash
python dev/server.py
```

Run the gateway:

```bash
python -m ecoadapt_exporter
```

## Reliability Considerations

The application was designed to handle common failure scenarios in industrial IoT environments:

- Temporary loss of backend connectivity.
- Modbus communication failures.
- Invalid measurement values.
- Network interruptions during telemetry transmission.
- Buffer saturation.
- Application shutdown.

A bounded queue prevents unlimited memory consumption. When the queue reaches its configured capacity, the overflow policy determines how older messages are handled.

The transport layer uses exponential backoff with jitter to avoid aggressive reconnection attempts.

## Testing

The project includes several levels of automated tests:

- Unit tests for individual components.
- Integration tests for communication between components.
- Reliability tests for failure scenarios.
- End-to-end tests using local development services.

Run the test suite with:

```bash
pytest
```

## Design Goals

The main engineering goals behind this project were:

1. Separate data acquisition from network communication.
2. Prevent blocking operations from interfering with asynchronous tasks.
3. Handle temporary communication failures.
4. Keep memory usage bounded.
5. Make the system easier to test and maintain.
6. Support deployment as a Linux service.

## Limitations

This project is a software prototype. Automated tests and local simulations do not replace validation with the target energy meter and production backend.

Hardware-specific communication behavior and deployment conditions should be validated before production use.

```

**Antes de publicarlo:** verifica que la estructura del README coincida con la versión definitiva del repositorio y añade una licencia únicamente si realmente quieres conceder esos permisos de uso.

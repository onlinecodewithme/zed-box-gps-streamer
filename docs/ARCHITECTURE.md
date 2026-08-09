# Architecture

## System Overview

```
┌────────────────────────────────────────────────────────────────┐
│  NVIDIA Jetson Orin NX (JetPack 6, R36.3.0)                   │
│                                                                │
│  ┌──────────┐    ┌──────────────────────────────────────────┐  │
│  │  u-blox  │    │  GPS Streamer Application                │  │
│  │  ZED-F9P │───▶│                                          │  │
│  │  GNSS    │    │  ┌────────────┐   ┌───────────────────┐  │  │
│  │          │    │  │ GPS Reader │──▶│ ZMQ PUB :5555     │──┼──┼──▶ Robots, ROS
│  └──────────┘    │  │ (gpsd)     │   │ (MessagePack)     │  │  │    Python scripts
│  /dev/ttyACM0    │  │            │   └───────────────────┘  │  │
│       │          │  │            │   ┌───────────────────┐  │  │
│       ▼          │  │            │──▶│ FastAPI :8080     │──┼──┼──▶ Browsers
│  ┌──────────┐    │  │            │   │  ├── REST API     │  │  │    HTTP clients
│  │  gpsd    │───▶│  │            │   │  ├── WebSocket    │  │  │
│  │  daemon  │    │  └────────────┘   │  └── Dashboard    │  │  │
│  │  :2947   │    │                   └───────────────────┘  │  │
│  └──────────┘    └──────────────────────────────────────────┘  │
│                                                                │
└────────────────────────────────────────────────────────────────┘
```

## Data Flow

1. **u-blox ZED-F9P** outputs NMEA/UBX sentences at 25Hz via USB CDC ACM (`/dev/ttyACM0`)
2. **gpsd** daemon parses the raw GNSS data and serves it over a JSON socket on `localhost:2947`
3. **GPS Reader** (`gps_reader.py`) connects to gpsd asynchronously, parsing TPV (position) and SKY (satellite) messages
4. Each position update is simultaneously:
   - **MessagePack-encoded** and published on the ZeroMQ PUB socket (topic: `gps.position`)
   - **JSON-encoded** and broadcast to all connected WebSocket clients
   - **Cached** for the REST API's latest-position endpoint

## Component Details

### GPS Reader (`gps_streamer/gps_reader.py`)

- **Protocol**: Native gpsd JSON streaming (no polling)
- **Reconnection**: Exponential backoff (0.5s → 30s max)
- **Rate tracking**: Rolling window (1-second) message rate calculation
- **Thread safety**: GIL-protected latest position cache

### ZeroMQ Publisher

- **Pattern**: PUB/SUB (fan-out, no broker needed)
- **Serialization**: MessagePack (~147 bytes/message)
- **HWM**: 100 messages (drops oldest on overflow)
- **Wire latency**: ~50µs on LAN
- **Auto-reconnect**: Built into ZMQ subscribers

### FastAPI Server

- **Framework**: FastAPI + Uvicorn (async, production-grade)
- **Lifespan**: Manages GPS reader + ZMQ lifecycle
- **WebSocket**: Server-push with 30s heartbeat
- **Static files**: Dashboard served from `/static/`

### Web Dashboard (`static/`)

- **Map**: Leaflet.js with CARTO dark tiles
- **Sky Plot**: HTML5 Canvas with real-time satellite rendering
- **Connection**: WebSocket with exponential-backoff reconnect
- **Design**: Dark glassmorphism, Inter + JetBrains Mono fonts

## Configuration Precedence

```
Environment variables  →  config/config.yaml  →  Built-in defaults
(highest priority)                                (lowest priority)
```

## Systemd Integration

```
gpsd.service  →  gps-streamer.service
(Requires)        (starts after gpsd)
```

The service is configured with:
- **Auto-restart** on failure (5s delay, max 5 restarts per 60s)
- **Security hardening** (NoNewPrivileges, ProtectSystem, PrivateTmp)
- **Resource limits** (256MB RAM, 50% CPU)
- **Journal logging** (viewable via `journalctl -u gps-streamer`)

## Network Ports

| Port | Protocol | Service | Purpose |
|------|----------|---------|---------|
| 2947 | TCP | gpsd | GPS daemon (localhost only) |
| 5555 | TCP | ZeroMQ PUB | Machine-to-machine GPS stream |
| 8080 | TCP | HTTP/WS | REST API, WebSocket, Dashboard |

# GPS Coordinate Streamer

Production-grade, real-time GPS position streaming from **u-blox ZED-F9P** on NVIDIA Jetson.  
Publishes at **25Hz** over **ZeroMQ PUB/SUB** and **WebSocket**, with a live monitoring dashboard.

---

## Features

- **25Hz position streaming** from u-blox ZED-F9P (RTK-capable, multi-GNSS)
- **ZeroMQ PUB/SUB** — ultra-low latency (~50µs), MessagePack-encoded, no broker needed
- **WebSocket** — real-time browser-compatible stream (JSON)
- **REST API** — latest position, satellite info, health metrics
- **Web Dashboard** — dark-themed live monitoring with map, sky plot, and stats
- **Systemd service** — auto-start at boot, auto-restart on failure
- **Configurable** — YAML config with environment variable overrides

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  NVIDIA Jetson Orin NX                                      │
│                                                             │
│  u-blox ZED-F9P ──▶ gpsd ──▶ GPS Reader ──┬──▶ ZMQ :5555  │
│                                            └──▶ HTTP :8080  │
│                                                 ├── REST    │
│                                                 ├── WS      │
│                                                 └── Web UI  │
└─────────────────────────────────────────────────────────────┘
```

## Quick Start

```bash
# Install dependencies
pip3 install -r requirements.txt

# Run (foreground)
python3 -m gps_streamer

# Or use make
make run
```

**Access points:**
- Dashboard: `http://<jetson-ip>:8080`
- REST API: `http://<jetson-ip>:8080/api/position`
- WebSocket: `ws://<jetson-ip>:8080/ws/stream`
- ZeroMQ: `tcp://<jetson-ip>:5555`
- API Docs: `http://<jetson-ip>:8080/docs`

## Install as System Service

```bash
# One-step install (installs deps, enables gpsd + gps-streamer at boot)
chmod +x scripts/install.sh
sudo scripts/install.sh
```

After installation, the GPS streamer starts automatically on every boot.

The installer renders `systemd/gps-streamer.service` for the invoking user and
the project's actual location, so the repo can live anywhere. Overrides:

```bash
sudo GPS_SERVICE_USER=user scripts/install.sh   # run service as another user
sudo GPSD_MODE=skip scripts/install.sh          # never touch gpsd
sudo GPSD_MODE=systemd scripts/install.sh       # force bundled gpsd.service
```

`GPSD_MODE=auto` (default) leaves gpsd alone if it is already launched from
root's crontab or an existing systemd unit, to avoid two gpsd instances at boot.

**Service commands:**

```bash
make status          # Check service status
make logs            # Follow live logs
make restart         # Restart service
make stop            # Stop service
sudo scripts/uninstall.sh   # Remove service
```

## Project Structure

```
xavier_gps_streamer/
├── gps_streamer/              # Python package
│   ├── __init__.py            #   Package metadata
│   ├── __main__.py            #   Entry point (python -m gps_streamer)
│   ├── config.py              #   Configuration management
│   ├── models.py              #   Data models (GPSPosition, SatelliteInfo)
│   ├── gps_reader.py          #   Async gpsd client
│   └── server.py              #   FastAPI + ZMQ server
├── static/                    # Web dashboard
│   ├── index.html             #   Dashboard HTML
│   ├── style.css              #   Dark theme styles
│   └── app.js                 #   WebSocket client + map + sky plot
├── clients/                   # Example subscriber clients
│   ├── zmq_subscriber.py      #   ZMQ subscriber (run on remote devices)
│   └── ws_client.py           #   WebSocket client
├── config/                    # Configuration
│   ├── config.yaml            #   Active configuration
│   └── config.example.yaml    #   Reference / template
├── systemd/                   # Service files
│   ├── gps-streamer.service   #   Systemd unit template (rendered by install.sh)
│   └── gpsd.service           #   Optional gpsd unit
├── scripts/                   # Deployment
│   ├── install.sh             #   One-step installer
│   └── uninstall.sh           #   Service removal
├── docs/                      # Documentation
│   ├── API.md                 #   REST / WebSocket / ZMQ API reference
│   ├── ARCHITECTURE.md        #   System design and data flow
│   ├── CONFIGURATION.md       #   All config options + env vars
│   └── TROUBLESHOOTING.md     #   Common issues and solutions
├── tests/                     # Unit tests
│   └── test_models.py         #   Model + serialization tests
├── requirements.txt           # Python dependencies
├── Makefile                   # Development + service shortcuts
├── README.md                  # This file
├── LICENSE                    # MIT License
└── .gitignore
```

## Receiving GPS Data

### ZeroMQ (Machine-to-Machine)

From any device on the network:

```bash
pip install pyzmq msgpack
python3 clients/zmq_subscriber.py --host 192.168.1.110
```

Or in your own code:

```python
import zmq, msgpack

ctx = zmq.Context()
sub = ctx.socket(zmq.SUB)
sub.connect("tcp://192.168.1.110:5555")
sub.setsockopt_string(zmq.SUBSCRIBE, "gps.position")

while True:
    topic, payload = sub.recv_multipart()
    pos = msgpack.unpackb(payload, raw=False)
    print(f"{pos['lat']:.7f}, {pos['lon']:.7f}  mode={pos['mode']}  sats={pos['sats']}")
```

### WebSocket (Browser / Python)

```bash
python3 clients/ws_client.py --host 192.168.1.110
```

### REST API

```bash
curl http://192.168.1.110:8080/api/position
curl http://192.168.1.110:8080/api/satellites
curl http://192.168.1.110:8080/api/health
```

## Configuration

Edit `config/config.yaml` or override with environment variables:

| Variable | Default | Description |
|----------|---------|-------------|
| `GPS_UPDATE_RATE` | `25` | Update rate in Hz (1-25) |
| `ZMQ_BIND` | `tcp://*:5555` | ZMQ PUB bind address |
| `HTTP_PORT` | `8080` | HTTP/WebSocket port |
| `LOG_LEVEL` | `INFO` | Logging level |

See [docs/CONFIGURATION.md](docs/CONFIGURATION.md) for the full reference.

## Documentation

| Document | Description |
|----------|-------------|
| [API Reference](docs/API.md) | REST, WebSocket, and ZeroMQ endpoints |
| [Architecture](docs/ARCHITECTURE.md) | System design, data flow, component details |
| [Configuration](docs/CONFIGURATION.md) | All options, env vars, tuning |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Common issues and solutions |

## Hardware

- **Platform**: NVIDIA Jetson Orin NX (JetPack 6)
- **GPS**: u-blox ZED-F9P (RTK, multi-constellation: GPS/GLONASS/Galileo/BeiDou)
- **Interface**: USB CDC ACM (`/dev/ttyACM0`)

## License

MIT — see [LICENSE](LICENSE)

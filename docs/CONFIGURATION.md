# Configuration Guide

## Configuration File

The primary configuration file is `config/config.yaml`. A reference copy is kept at `config/config.example.yaml`.

```yaml
# GPS Streamer Configuration
# ──────────────────────────

gps:
  gpsd_host: "127.0.0.1"      # gpsd daemon host
  gpsd_port: 2947              # gpsd daemon port
  update_rate_hz: 25           # Target update rate (max 25 for ZED-F9P)
  device_name: "ZED-F9P"      # Device identifier in messages

zmq:
  bind_address: "tcp://*:5555" # ZeroMQ PUB socket bind
  topic: "gps.position"        # Message topic prefix
  hwm: 100                     # High-water mark (queue depth)

http:
  host: "0.0.0.0"              # HTTP server bind address
  port: 8080                   # HTTP server port
  cors_origins: []             # CORS origins (empty = allow all)

logging:
  level: "INFO"                # DEBUG, INFO, WARNING, ERROR
  format: "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
```

## Environment Variable Overrides

Environment variables take precedence over the config file. Useful for Docker, systemd, or quick testing.

| Variable | Config Path | Type | Default | Example |
|----------|------------|------|---------|---------|
| `GPS_HOST` | `gps.gpsd_host` | string | `127.0.0.1` | `GPS_HOST=10.0.0.1` |
| `GPS_PORT` | `gps.gpsd_port` | int | `2947` | `GPS_PORT=2948` |
| `GPS_UPDATE_RATE` | `gps.update_rate_hz` | int | `25` | `GPS_UPDATE_RATE=10` |
| `GPS_DEVICE_NAME` | `gps.device_name` | string | `ZED-F9P` | `GPS_DEVICE_NAME=MyGPS` |
| `ZMQ_BIND` | `zmq.bind_address` | string | `tcp://*:5555` | `ZMQ_BIND=tcp://*:6666` |
| `ZMQ_TOPIC` | `zmq.topic` | string | `gps.position` | `ZMQ_TOPIC=vehicle.gps` |
| `ZMQ_HWM` | `zmq.hwm` | int | `100` | `ZMQ_HWM=50` |
| `HTTP_HOST` | `http.host` | string | `0.0.0.0` | `HTTP_HOST=127.0.0.1` |
| `HTTP_PORT` | `http.port` | int | `8080` | `HTTP_PORT=9090` |
| `LOG_LEVEL` | `logging.level` | string | `INFO` | `LOG_LEVEL=DEBUG` |

**Example:** Override the update rate and port:

```bash
GPS_UPDATE_RATE=10 HTTP_PORT=9090 python -m gps_streamer
```

## Configuration Precedence

```
Environment Variables  >  config.yaml  >  Built-in Defaults
```

## ZMQ High-Water Mark (HWM)

The `zmq.hwm` setting controls how many messages are queued before dropping. Tune based on:

- **Low-latency, fast consumers** (robotics): `hwm: 10` — drops stale data quickly
- **Reliable delivery** (logging): `hwm: 1000` — buffers more data
- **Default** (balanced): `hwm: 100`

## CORS Configuration

To restrict which web origins can access the API:

```yaml
http:
  cors_origins:
    - "http://192.168.1.100:3000"
    - "https://my-dashboard.local"
```

Leave empty (`cors_origins: []`) to allow all origins (suitable for trusted LANs).

## Update Rate

The u-blox ZED-F9P supports output rates from 1Hz to 25Hz. Higher rates provide:
- **Better temporal resolution** for moving platforms
- **Higher CPU usage** on the Jetson (~2% at 25Hz)

For stationary applications, 1-5Hz is typically sufficient.

> **Note:** The actual rate depends on gpsd's output, which may be lower than the configured rate if the receiver is in power-saving mode or has limited satellite visibility.

### Setting the receiver's rate

`update_rate_hz` does **not** configure the receiver. The F9P ships at 1Hz
(`CFG-RATE-MEAS = 1000` ms); set its measurement period with gpsd's `ubxtool`
(gpsd must be running). `-P 27.31` is the receiver's protocol version as
reported by gpsd (`PROTVER=` in the streamer's startup log).

```bash
# If ubxtool fails with "failed to import gps", point it at gpsd's bindings:
UBX="env PYTHONPATH=/usr/local/lib/python3/dist-packages python3 /usr/local/bin/ubxtool"

$UBX -P 27.31 -g CFG-RATE-MEAS              # read current period (ms)
$UBX -P 27.31 -z CFG-RATE-MEAS,40,1         # 25Hz in RAM only (test)
$UBX -P 27.31 -z CFG-RATE-MEAS,40,6         # persist to BBR + flash
$UBX -P 27.31 -z CFG-RATE-MEAS,1000,7       # revert to 1Hz everywhere
```

Layer bitmask for `-z`: `1` = RAM, `2` = BBR, `4` = flash. Confirm the
achieved rate with `curl http://<host>:8080/api/health` (`message_rate_hz`).
The receiver may not sustain 25Hz with all constellations once it has a fix
or RTK; if the rate falls short, use 50 ms (20Hz) or 100 ms (10Hz).

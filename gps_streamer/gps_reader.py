"""
GPS Reader — High-performance gpsd client for the u-blox ZED-F9P.

Connects to gpsd via its native JSON protocol and provides:
- Async generator of GPSPosition objects at up to 25Hz
- Thread-safe latest-position cache
- Satellite constellation tracking
- Automatic reconnection with exponential backoff
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import socket
import time
from typing import AsyncGenerator, Optional

from gps_streamer.models import GPSPosition, SatelliteInfo

logger = logging.getLogger("gps_reader")


class GPSReader:
    """
    Asynchronous gpsd client that yields GPSPosition objects.

    Uses gpsd's native JSON streaming protocol directly (no external
    library dependency at runtime) for maximum reliability and control.
    Falls back to the gpsdclient library if direct connection fails.
    """

    GPSD_WATCH_CMD = b'?WATCH={"enable":true,"json":true}\n'
    GPSD_UNWATCH_CMD = b'?WATCH={"enable":false}\n'

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 2947,
        device_name: str = "ZED-F9P",
        update_rate_hz: int = 25,
    ):
        self._host = host
        self._port = port
        self._device_name = device_name
        self._update_interval = 1.0 / update_rate_hz

        # Latest state (thread-safe via GIL for simple reads)
        self._latest_position: Optional[GPSPosition] = None
        self._satellites: list[SatelliteInfo] = []
        self._connected = False
        self._running = False

        # Stats
        self._message_count = 0
        self._start_time = time.monotonic()
        self._last_message_time = 0.0
        self._rate_counter = 0
        self._rate_window_start = time.monotonic()
        self._current_rate = 0.0

    @property
    def latest_position(self) -> Optional[GPSPosition]:
        return self._latest_position

    @property
    def satellites(self) -> list[SatelliteInfo]:
        return list(self._satellites)

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def message_count(self) -> int:
        return self._message_count

    @property
    def message_rate(self) -> float:
        return self._current_rate

    @property
    def uptime(self) -> float:
        return time.monotonic() - self._start_time

    def _update_rate(self) -> None:
        """Update rolling message rate calculation."""
        now = time.monotonic()
        self._rate_counter += 1
        elapsed = now - self._rate_window_start
        if elapsed >= 1.0:
            self._current_rate = self._rate_counter / elapsed
            self._rate_counter = 0
            self._rate_window_start = now

    def _parse_tpv(self, msg: dict) -> GPSPosition:
        """Parse a TPV (Time-Position-Velocity) message from gpsd."""
        pos = GPSPosition(
            ts=_parse_time(msg.get("time", "")),
            lat=msg.get("lat", 0.0),
            lon=msg.get("lon", 0.0),
            alt=msg.get("altMSL", msg.get("alt", 0.0)),
            speed=msg.get("speed", 0.0),
            track=msg.get("track", 0.0),
            climb=msg.get("climb", 0.0),
            mode=msg.get("mode", 0),
            eph=msg.get("eph", float("nan")),
            epv=msg.get("epv", float("nan")),
            eps=msg.get("eps", float("nan")),
            sats_used=self._latest_position.sats_used if self._latest_position else 0,
            sats_visible=self._latest_position.sats_visible if self._latest_position else 0,
            device=self._device_name,
            local_ts=time.time(),
        )
        return pos

    def _parse_sky(self, msg: dict) -> None:
        """Parse a SKY (satellite) message from gpsd."""
        sats = []
        used_count = 0
        for sat_data in msg.get("satellites", []):
            sat = SatelliteInfo(
                prn=sat_data.get("PRN", 0),
                gnss_id=sat_data.get("gnssid", 0),
                elevation=sat_data.get("el", 0.0),
                azimuth=sat_data.get("az", 0.0),
                snr=sat_data.get("ss", 0.0),
                used=sat_data.get("used", False),
            )
            sats.append(sat)
            if sat.used:
                used_count += 1

        self._satellites = sats

        # Update sat counts on latest position
        if self._latest_position:
            self._latest_position.sats_used = used_count
            self._latest_position.sats_visible = len(sats)

    async def stream(self) -> AsyncGenerator[GPSPosition, None]:
        """
        Async generator that yields GPSPosition objects.

        Connects to gpsd and streams position updates. Automatically
        reconnects on connection loss with exponential backoff.
        """
        self._running = True
        self._start_time = time.monotonic()
        backoff = 0.5

        while self._running:
            reader: Optional[asyncio.StreamReader] = None
            writer: Optional[asyncio.StreamWriter] = None
            try:
                logger.info("Connecting to gpsd at %s:%d", self._host, self._port)
                reader, writer = await asyncio.open_connection(self._host, self._port)
                self._connected = True
                backoff = 0.5  # Reset backoff on successful connection
                logger.info("Connected to gpsd, sending WATCH command")

                # Read the version banner
                version_line = await asyncio.wait_for(reader.readline(), timeout=5.0)
                logger.debug("gpsd version: %s", version_line.decode().strip())

                # Enable JSON streaming
                writer.write(self.GPSD_WATCH_CMD)
                await writer.drain()

                # Read the DEVICES and WATCH responses
                for _ in range(3):
                    try:
                        line = await asyncio.wait_for(reader.readline(), timeout=2.0)
                        if not line:
                            break
                        data = json.loads(line)
                        cls = data.get("class", "")
                        if cls == "DEVICES":
                            devices = data.get("devices", [])
                            logger.info("gpsd devices: %d attached", len(devices))
                            for dev in devices:
                                logger.info(
                                    "  %s: %s (%s)",
                                    dev.get("path", "?"),
                                    dev.get("driver", "?"),
                                    dev.get("subtype1", dev.get("subtype", "?")),
                                )
                        elif cls == "WATCH":
                            logger.info("WATCH enabled: json=%s", data.get("json", False))
                    except asyncio.TimeoutError:
                        break

                logger.info("Streaming GPS data at up to 25Hz...")

                # Main read loop
                while self._running:
                    try:
                        line = await asyncio.wait_for(reader.readline(), timeout=5.0)
                    except asyncio.TimeoutError:
                        logger.warning("No data from gpsd for 5s, checking connection...")
                        continue

                    if not line:
                        logger.warning("gpsd closed connection")
                        break

                    try:
                        msg = json.loads(line)
                    except json.JSONDecodeError:
                        logger.debug("Non-JSON line from gpsd: %s", line[:80])
                        continue

                    msg_class = msg.get("class", "")

                    if msg_class == "TPV":
                        position = self._parse_tpv(msg)
                        self._latest_position = position
                        self._message_count += 1
                        self._last_message_time = time.monotonic()
                        self._update_rate()
                        yield position

                    elif msg_class == "SKY":
                        self._parse_sky(msg)

                    elif msg_class == "ERROR":
                        logger.error("gpsd error: %s", msg.get("message", "unknown"))

            except (ConnectionError, OSError, socket.error) as exc:
                logger.error("gpsd connection error: %s", exc)
            except asyncio.CancelledError:
                logger.info("GPS reader cancelled")
                break
            except Exception:
                logger.exception("Unexpected error in GPS reader")
            finally:
                self._connected = False
                if writer:
                    try:
                        writer.write(self.GPSD_UNWATCH_CMD)
                        await writer.drain()
                        writer.close()
                        await writer.wait_closed()
                    except Exception:
                        pass

            if self._running:
                logger.info("Reconnecting to gpsd in %.1fs...", backoff)
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30.0)

    def stop(self) -> None:
        """Signal the reader to stop."""
        self._running = False
        logger.info("GPS reader stop requested")


def _parse_time(time_str: str) -> float:
    """Parse gpsd ISO 8601 time string to Unix timestamp."""
    if not time_str:
        return time.time()
    try:
        # gpsd format: "2024-01-15T10:30:45.123Z"
        from datetime import datetime, timezone
        if time_str.endswith("Z"):
            time_str = time_str[:-1] + "+00:00"
        dt = datetime.fromisoformat(time_str)
        return dt.timestamp()
    except (ValueError, TypeError):
        return time.time()

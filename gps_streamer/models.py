"""
Pydantic data models for GPS Streamer.

Defines the canonical data structures for GPS positions, satellite info,
and health/status reporting used across ZMQ, WebSocket, and REST interfaces.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from enum import IntEnum
from typing import Optional


class FixMode(IntEnum):
    """GPS fix quality modes as reported by gpsd."""
    NO_DATA = 0
    NO_FIX = 1
    FIX_2D = 2
    FIX_3D = 3


@dataclass(slots=True)
class GPSPosition:
    """A single GPS position report (TPV message)."""
    ts: float = 0.0                    # Unix timestamp (from GPS)
    lat: float = 0.0                   # Latitude (WGS84 degrees)
    lon: float = 0.0                   # Longitude (WGS84 degrees)
    alt: float = 0.0                   # Altitude above MSL (meters)
    speed: float = 0.0                 # Ground speed (m/s)
    track: float = 0.0                 # Course over ground (degrees true)
    climb: float = 0.0                 # Vertical speed (m/s)
    mode: int = 0                      # Fix mode (0-3)
    eph: float = float("nan")         # Horizontal position error (meters)
    epv: float = float("nan")         # Vertical position error (meters)
    eps: float = float("nan")         # Speed error (m/s)
    sats_used: int = 0                 # Satellites used in fix
    sats_visible: int = 0              # Satellites visible
    device: str = "ZED-F9P"            # Device name
    local_ts: float = field(default_factory=time.time)  # Local receipt time

    @property
    def has_fix(self) -> bool:
        return self.mode >= FixMode.FIX_2D

    def to_dict(self) -> dict:
        """Convert to dictionary for serialization."""
        d = asdict(self)
        # Replace NaN with None for JSON compatibility
        for key in ("eph", "epv", "eps"):
            import math
            if math.isnan(d[key]):
                d[key] = None
        return d

    def to_compact(self) -> dict:
        """Compact dict for ZMQ MessagePack (only essential fields)."""
        return {
            "ts": self.ts,
            "lat": self.lat,
            "lon": self.lon,
            "alt": self.alt,
            "speed": self.speed,
            "track": self.track,
            "climb": self.climb,
            "mode": self.mode,
            "eph": self.eph if not (self.eph != self.eph) else -1.0,
            "epv": self.epv if not (self.epv != self.epv) else -1.0,
            "sats": self.sats_used,
            "dev": self.device,
        }


@dataclass(slots=True)
class SatelliteInfo:
    """Information about a single satellite."""
    prn: int = 0               # Satellite PRN number
    gnss_id: int = 0           # GNSS system (0=GPS, 1=SBAS, 2=Galileo, 3=BeiDou, 5=QZSS, 6=GLONASS)
    elevation: float = 0.0     # Elevation angle (degrees)
    azimuth: float = 0.0       # Azimuth angle (degrees)
    snr: float = 0.0           # Signal-to-noise ratio (dB-Hz)
    used: bool = False         # Whether used in fix

    def to_dict(self) -> dict:
        return asdict(self)

    @staticmethod
    def gnss_name(gnss_id: int) -> str:
        return {0: "GPS", 1: "SBAS", 2: "Galileo", 3: "BeiDou", 5: "QZSS", 6: "GLONASS"}.get(gnss_id, "Unknown")


@dataclass
class HealthStatus:
    """System health and performance metrics."""
    uptime_seconds: float = 0.0
    gps_connected: bool = False
    fix_mode: int = 0
    message_rate_hz: float = 0.0
    messages_published: int = 0
    zmq_subscribers: int = 0
    ws_clients: int = 0
    last_fix_time: Optional[float] = None
    last_position: Optional[dict] = None

    def to_dict(self) -> dict:
        return asdict(self)

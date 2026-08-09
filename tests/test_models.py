"""
Unit tests for GPS Streamer models.
"""

import math
import json
import msgpack

from gps_streamer.models import GPSPosition, SatelliteInfo, HealthStatus, FixMode


class TestGPSPosition:
    """Tests for the GPSPosition dataclass."""

    def test_default_no_fix(self):
        pos = GPSPosition()
        assert not pos.has_fix
        assert pos.mode == 0
        assert pos.lat == 0.0
        assert pos.lon == 0.0

    def test_3d_fix(self):
        pos = GPSPosition(lat=37.7749, lon=-122.4194, alt=10.5, mode=3)
        assert pos.has_fix
        assert pos.mode == FixMode.FIX_3D

    def test_2d_fix(self):
        pos = GPSPosition(mode=2)
        assert pos.has_fix

    def test_to_dict_nan_handling(self):
        pos = GPSPosition(eph=float("nan"), epv=float("nan"), eps=float("nan"))
        d = pos.to_dict()
        assert d["eph"] is None
        assert d["epv"] is None
        assert d["eps"] is None

    def test_to_dict_with_values(self):
        pos = GPSPosition(lat=37.7749, lon=-122.4194, eph=1.5, epv=2.0, eps=0.5)
        d = pos.to_dict()
        assert d["lat"] == 37.7749
        assert d["lon"] == -122.4194
        assert d["eph"] == 1.5
        assert d["epv"] == 2.0

    def test_to_dict_json_serializable(self):
        pos = GPSPosition(lat=37.7749, lon=-122.4194, mode=3, sats_used=12)
        d = pos.to_dict()
        json_str = json.dumps(d)
        parsed = json.loads(json_str)
        assert parsed["lat"] == 37.7749
        assert parsed["sats_used"] == 12

    def test_to_compact(self):
        pos = GPSPosition(lat=37.7749, lon=-122.4194, alt=10.5, mode=3, sats_used=12)
        compact = pos.to_compact()
        assert compact["lat"] == 37.7749
        assert compact["sats"] == 12
        assert compact["dev"] == "ZED-F9P"
        assert "sats_used" not in compact  # Uses short key 'sats'

    def test_compact_nan_replaced(self):
        pos = GPSPosition(eph=float("nan"))
        compact = pos.to_compact()
        assert compact["eph"] == -1.0  # NaN replaced with -1.0

    def test_msgpack_roundtrip(self):
        pos = GPSPosition(lat=37.7749295, lon=-122.4194155, alt=10.5, mode=3, sats_used=12)
        packed = msgpack.packb(pos.to_compact(), use_bin_type=True)
        unpacked = msgpack.unpackb(packed, raw=False)
        assert unpacked["lat"] == 37.7749295
        assert unpacked["lon"] == -122.4194155
        assert unpacked["mode"] == 3

    def test_msgpack_compact_size(self):
        pos = GPSPosition(lat=37.7749295, lon=-122.4194155, alt=10.5, mode=3, sats_used=12)
        packed = msgpack.packb(pos.to_compact(), use_bin_type=True)
        assert len(packed) < 200  # Should be ~147 bytes


class TestSatelliteInfo:
    """Tests for the SatelliteInfo dataclass."""

    def test_basic(self):
        sat = SatelliteInfo(prn=8, gnss_id=0, elevation=45.0, azimuth=120.0, snr=32.0, used=True)
        assert sat.prn == 8
        assert sat.used is True

    def test_to_dict(self):
        sat = SatelliteInfo(prn=8, gnss_id=0)
        d = sat.to_dict()
        assert d["prn"] == 8
        assert d["gnss_id"] == 0

    def test_gnss_names(self):
        assert SatelliteInfo.gnss_name(0) == "GPS"
        assert SatelliteInfo.gnss_name(2) == "Galileo"
        assert SatelliteInfo.gnss_name(3) == "BeiDou"
        assert SatelliteInfo.gnss_name(6) == "GLONASS"
        assert SatelliteInfo.gnss_name(99) == "Unknown"


class TestHealthStatus:
    """Tests for the HealthStatus dataclass."""

    def test_defaults(self):
        health = HealthStatus()
        assert health.uptime_seconds == 0.0
        assert health.gps_connected is False

    def test_to_dict(self):
        health = HealthStatus(uptime_seconds=100.0, gps_connected=True, fix_mode=3, ws_clients=2)
        d = health.to_dict()
        assert d["uptime_seconds"] == 100.0
        assert d["gps_connected"] is True
        assert d["ws_clients"] == 2


class TestFixMode:
    """Tests for the FixMode enum."""

    def test_values(self):
        assert FixMode.NO_DATA == 0
        assert FixMode.NO_FIX == 1
        assert FixMode.FIX_2D == 2
        assert FixMode.FIX_3D == 3

"""
GPS Streamer — Real-time GPS coordinate streaming for NVIDIA Jetson.

Reads from u-blox ZED-F9P via gpsd and publishes positions over
ZeroMQ PUB/SUB (25Hz, MessagePack) and WebSocket/REST (FastAPI).
"""

__version__ = "1.0.0"
__author__ = "GPS Streamer"

#!/usr/bin/env python3
"""
GPS Streamer — Entry Point

Allows running the package as:
    python -m gps_streamer
    python -m gps_streamer --config config/config.yaml
"""

from __future__ import annotations

import argparse
import logging
import sys

from gps_streamer import __version__
from gps_streamer.config import load_config
from gps_streamer.server import create_app


def main() -> None:
    parser = argparse.ArgumentParser(
        description="GPS Coordinate Streamer — Real-time GPS over ZeroMQ + WebSocket",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m gps_streamer                           # Default config
  python -m gps_streamer -c config/config.yaml     # Custom config
  GPS_UPDATE_RATE=10 python -m gps_streamer        # Override via env
        """,
    )
    parser.add_argument(
        "--config", "-c",
        default="config/config.yaml",
        help="Path to configuration file (default: config/config.yaml)",
    )
    parser.add_argument(
        "--version", "-V",
        action="version",
        version=f"GPS Streamer {__version__}",
    )
    args = parser.parse_args()

    # Load configuration
    config = load_config(args.config)

    # Setup logging
    logging.basicConfig(
        level=getattr(logging, config["logging"]["level"].upper(), logging.INFO),
        format=config["logging"]["format"],
        stream=sys.stdout,
    )

    logger = logging.getLogger("gps_streamer")
    logger.info("=" * 60)
    logger.info("GPS Coordinate Streamer v%s", __version__)
    logger.info("=" * 60)
    logger.info("GPS:  gpsd @ %s:%d, %dHz, device=%s",
                config["gps"]["gpsd_host"],
                config["gps"]["gpsd_port"],
                config["gps"]["update_rate_hz"],
                config["gps"]["device_name"])
    logger.info("ZMQ:  PUB on %s, topic=%s, HWM=%d",
                config["zmq"]["bind_address"],
                config["zmq"]["topic"],
                config["zmq"]["hwm"])
    logger.info("HTTP: %s:%d",
                config["http"]["host"],
                config["http"]["port"])
    logger.info("=" * 60)

    # Create app and run
    app = create_app(config)

    import uvicorn
    uvicorn.run(
        app,
        host=config["http"]["host"],
        port=config["http"]["port"],
        log_level=config["logging"]["level"].lower(),
        access_log=False,
        ws_ping_interval=20,
        ws_ping_timeout=20,
    )


if __name__ == "__main__":
    main()

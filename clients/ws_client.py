#!/usr/bin/env python3
"""
GPS WebSocket Client — Example

Connects to the GPS Streamer WebSocket endpoint and prints
real-time position updates.

Usage:
    python3 ws_client.py                              # Default: localhost:8080
    python3 ws_client.py --host 192.168.1.110          # Remote host
    python3 ws_client.py --host 192.168.1.110 --port 8080

Requirements:
    pip install websockets
"""

from __future__ import annotations

import argparse
import asyncio
import json
import signal
import sys
import time


async def main():
    parser = argparse.ArgumentParser(
        description="GPS WebSocket Client — receive real-time GPS data",
    )
    parser.add_argument(
        "--host", default="localhost",
        help="GPS Streamer host (default: localhost)",
    )
    parser.add_argument(
        "--port", type=int, default=8080,
        help="HTTP/WebSocket port (default: 8080)",
    )
    args = parser.parse_args()

    # Import here so the --help works without websockets installed
    try:
        import websockets
    except ImportError:
        print("ERROR: websockets package required. Install with: pip install websockets", file=sys.stderr)
        sys.exit(1)

    url = f"ws://{args.host}:{args.port}/ws/stream"
    print(f"[GPS-WS] Connecting to {url}")
    print(f"[GPS-WS] Press Ctrl+C to stop\n")

    msg_count = 0
    reconnect_delay = 1.0

    while True:
        try:
            async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                reconnect_delay = 1.0
                print(f"[GPS-WS] Connected!")

                async for message in ws:
                    try:
                        data = json.loads(message)
                    except json.JSONDecodeError:
                        continue

                    if data.get("type") == "heartbeat":
                        continue

                    msg_count += 1
                    mode = data.get("mode", 0)
                    mode_str = {0: "NONE", 1: "NOFIX", 2: "2D", 3: "3D"}.get(mode, "?")

                    if mode >= 2:
                        print(
                            f"[{msg_count:>7d}] {mode_str} "
                            f"lat={data.get('lat', 0):12.7f} "
                            f"lon={data.get('lon', 0):13.7f} "
                            f"alt={data.get('alt', 0):>7.1f}m "
                            f"speed={data.get('speed', 0):5.2f}m/s "
                            f"sats={data.get('sats_used', 0)}/{data.get('sats_visible', 0)}"
                        )
                    else:
                        print(f"[{msg_count:>7d}] {mode_str} — waiting for fix...")

        except KeyboardInterrupt:
            print(f"\n[GPS-WS] Disconnected. Received {msg_count} messages total")
            break
        except Exception as e:
            print(f"[GPS-WS] Connection error: {e}", file=sys.stderr)
            print(f"[GPS-WS] Reconnecting in {reconnect_delay:.0f}s...", file=sys.stderr)
            await asyncio.sleep(reconnect_delay)
            reconnect_delay = min(reconnect_delay * 1.5, 15)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass

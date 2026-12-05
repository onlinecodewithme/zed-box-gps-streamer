#!/usr/bin/env python3
"""
GPS ZeroMQ Subscriber — Example Client

Run this on any device on the same network to receive real-time
GPS data from the GPS Streamer at ~25Hz.

Usage:
    python3 zmq_subscriber.py                          # Default: localhost
    python3 zmq_subscriber.py --host 192.168.1.110      # Remote host
    python3 zmq_subscriber.py --host 192.168.1.110 -v   # Verbose output

Requirements:
    pip install pyzmq msgpack
"""

from __future__ import annotations

import argparse
import signal
import sys
import time

import msgpack
import zmq


def main():
    parser = argparse.ArgumentParser(
        description="GPS ZeroMQ Subscriber — receive real-time GPS data",
    )
    parser.add_argument(
        "--host", default="localhost",
        help="GPS Streamer host (default: localhost)",
    )
    parser.add_argument(
        "--port", type=int, default=5555,
        help="ZMQ PUB port (default: 5555)",
    )
    parser.add_argument(
        "--topic", default="gps.position",
        help="ZMQ topic filter (default: gps.position)",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true",
        help="Show all fields including accuracy and speed",
    )
    args = parser.parse_args()

    address = f"tcp://{args.host}:{args.port}"
    print(f"[GPS-SUB] Connecting to {address} (topic: {args.topic})")
    print(f"[GPS-SUB] Press Ctrl+C to stop\n")

    ctx = zmq.Context()
    sub = ctx.socket(zmq.SUB)
    sub.setsockopt(zmq.RCVHWM, 100)
    sub.setsockopt(zmq.RECONNECT_IVL, 1000)
    sub.setsockopt(zmq.RECONNECT_IVL_MAX, 10000)
    sub.setsockopt_string(zmq.SUBSCRIBE, args.topic)
    sub.connect(address)

    # Graceful shutdown
    running = True

    def handle_signal(sig, _frame):
        nonlocal running
        running = False
        print("\n[GPS-SUB] Shutting down...")

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    msg_count = 0
    rate_counter = 0
    rate_start = time.monotonic()

    try:
        while running:
            try:
                if sub.poll(timeout=1000) == 0:
                    continue

                frames = sub.recv_multipart(zmq.NOBLOCK)
                if len(frames) < 2:
                    continue

                topic = frames[0].decode("utf-8")
                data = msgpack.unpackb(frames[1], raw=False)

                msg_count += 1
                rate_counter += 1

                # Calculate rate
                now = time.monotonic()
                elapsed = now - rate_start
                if elapsed >= 2.0:
                    rate = rate_counter / elapsed
                    rate_counter = 0
                    rate_start = now
                else:
                    rate = 0

                # Format mode
                mode_str = {0: "NONE", 1: "NOFIX", 2: "2D", 3: "3D"}.get(data.get("mode", 0), "?")

                if args.verbose:
                    print(
                        f"[{msg_count:>7d}] "
                        f"mode={mode_str} "
                        f"lat={data.get('lat', 0):12.7f} "
                        f"lon={data.get('lon', 0):13.7f} "
                        f"alt={data.get('alt', 0):7.1f}m "
                        f"spd={data.get('speed', 0):5.2f}m/s "
                        f"trk={data.get('track', 0):5.1f}° "
                        f"eph={data.get('eph', -1):5.1f}m "
                        f"sats={data.get('sats', 0):2d} "
                        f"{'| ' + str(round(rate, 1)) + ' Hz' if rate > 0 else ''}"
                    )
                else:
                    if data.get("mode", 0) >= 2:
                        print(
                            f"[{msg_count:>7d}] "
                            f"{mode_str} "
                            f"{data.get('lat', 0):12.7f}, "
                            f"{data.get('lon', 0):13.7f} "
                            f"alt={data.get('alt', 0):.1f}m "
                            f"sats={data.get('sats', 0)} "
                            f"{'| ' + str(round(rate, 1)) + ' Hz' if rate > 0 else ''}"
                        )
                    else:
                        print(
                            f"[{msg_count:>7d}] {mode_str} — waiting for fix... "
                            f"(sats={data.get('sats', 0)})"
                        )

            except zmq.Again:
                continue
            except zmq.ZMQError as e:
                print(f"[GPS-SUB] ZMQ error: {e}", file=sys.stderr)
                time.sleep(1)

    finally:
        sub.close()
        ctx.term()
        print(f"[GPS-SUB] Received {msg_count} messages total")


if __name__ == "__main__":
    main()

"""
GPS Streamer — FastAPI + ZeroMQ Server

The core server that ties together GPS reading, ZeroMQ publishing,
and the FastAPI HTTP/WebSocket interface. This module defines the
FastAPI application and can be run via ``python -m gps_streamer``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

import msgpack
import zmq
import zmq.asyncio
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from gps_streamer.gps_reader import GPSReader
from gps_streamer.models import HealthStatus

logger = logging.getLogger("gps_streamer")

# ─── Global State ───────────────────────────────────────────────────────────

gps_reader: Optional[GPSReader] = None
zmq_context: Optional[zmq.asyncio.Context] = None
zmq_pub_socket: Optional[zmq.asyncio.Socket] = None
ws_clients: set[WebSocket] = set()
config: dict = {}
_gps_task: Optional[asyncio.Task] = None
_start_time: float = time.monotonic()

# Project root (for finding static/ directory)
PROJECT_ROOT = Path(__file__).resolve().parent.parent


# ─── GPS Processing Loop ───────────────────────────────────────────────────

async def gps_publish_loop() -> None:
    """
    Main GPS data processing loop.

    Reads positions from gpsd and publishes them simultaneously to:
    - ZeroMQ PUB socket (MessagePack encoded)
    - All connected WebSocket clients (JSON encoded)
    """
    global gps_reader, zmq_pub_socket

    logger.info("Starting GPS publish loop")

    async for position in gps_reader.stream():
        # ── Publish to ZeroMQ ──
        if zmq_pub_socket is not None:
            try:
                topic = config["zmq"]["topic"].encode("utf-8")
                payload = msgpack.packb(position.to_compact(), use_bin_type=True)
                await zmq_pub_socket.send_multipart([topic, payload], zmq.NOBLOCK)
            except zmq.Again:
                logger.debug("ZMQ HWM reached, dropping message")
            except Exception:
                logger.exception("ZMQ publish error")

        # ── Broadcast to WebSocket clients ──
        if ws_clients:
            ws_payload = json.dumps(position.to_dict())
            dead_clients = set()
            for ws in ws_clients.copy():
                try:
                    await ws.send_text(ws_payload)
                except Exception:
                    dead_clients.add(ws)
            ws_clients.difference_update(dead_clients)


# ─── FastAPI Application ───────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    """FastAPI lifespan: start GPS reader and ZMQ on startup, cleanup on shutdown."""
    global gps_reader, zmq_context, zmq_pub_socket, _gps_task, _start_time

    _start_time = time.monotonic()

    # Initialize GPS reader
    gps_reader = GPSReader(
        host=config["gps"]["gpsd_host"],
        port=config["gps"]["gpsd_port"],
        device_name=config["gps"]["device_name"],
        update_rate_hz=config["gps"]["update_rate_hz"],
    )

    # Initialize ZeroMQ PUB socket
    zmq_context = zmq.asyncio.Context()
    zmq_pub_socket = zmq_context.socket(zmq.PUB)
    zmq_pub_socket.setsockopt(zmq.SNDHWM, config["zmq"]["hwm"])
    zmq_pub_socket.setsockopt(zmq.LINGER, 0)
    bind_addr = config["zmq"]["bind_address"]
    zmq_pub_socket.bind(bind_addr)
    logger.info("ZMQ PUB socket bound to %s", bind_addr)

    # Start GPS processing loop
    _gps_task = asyncio.create_task(gps_publish_loop())

    logger.info(
        "GPS Streamer started — ZMQ on %s, HTTP on %s:%d",
        bind_addr,
        config["http"]["host"],
        config["http"]["port"],
    )

    yield

    # Shutdown
    logger.info("Shutting down GPS Streamer...")
    gps_reader.stop()
    if _gps_task:
        _gps_task.cancel()
        try:
            await _gps_task
        except asyncio.CancelledError:
            pass

    # Close all WebSocket clients
    for ws in ws_clients.copy():
        try:
            await ws.close()
        except Exception:
            pass
    ws_clients.clear()

    # Close ZMQ
    if zmq_pub_socket:
        zmq_pub_socket.close()
    if zmq_context:
        zmq_context.term()

    logger.info("GPS Streamer stopped")


def create_app(cfg: dict) -> FastAPI:
    """Create and configure the FastAPI application."""
    global config
    config = cfg

    application = FastAPI(
        title="GPS Coordinate Streamer",
        description="Real-time GPS data from u-blox ZED-F9P over ZeroMQ and WebSocket",
        version="1.0.0",
        lifespan=lifespan,
    )

    # CORS middleware
    application.add_middleware(
        CORSMiddleware,
        allow_origins=cfg.get("http", {}).get("cors_origins", []) or ["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ─── REST Endpoints ─────────────────────────────────────────

    @application.get("/api/position", tags=["GPS"])
    async def get_position():
        """Get the latest GPS position."""
        if gps_reader is None or gps_reader.latest_position is None:
            return JSONResponse(
                status_code=503,
                content={"error": "No GPS data available", "mode": 0},
            )
        return gps_reader.latest_position.to_dict()

    @application.get("/api/satellites", tags=["GPS"])
    async def get_satellites():
        """Get current satellite constellation."""
        if gps_reader is None:
            return JSONResponse(status_code=503, content={"error": "GPS reader not initialized"})
        sats = gps_reader.satellites
        return {
            "count": len(sats),
            "used": sum(1 for s in sats if s.used),
            "satellites": [s.to_dict() for s in sats],
        }

    @application.get("/api/health", tags=["System"])
    async def get_health():
        """System health and performance metrics."""
        status = HealthStatus(
            uptime_seconds=round(time.monotonic() - _start_time, 1),
            gps_connected=gps_reader.is_connected if gps_reader else False,
            fix_mode=gps_reader.latest_position.mode if gps_reader and gps_reader.latest_position else 0,
            message_rate_hz=round(gps_reader.message_rate, 1) if gps_reader else 0.0,
            messages_published=gps_reader.message_count if gps_reader else 0,
            zmq_subscribers=0,
            ws_clients=len(ws_clients),
            last_fix_time=(
                gps_reader.latest_position.ts
                if gps_reader and gps_reader.latest_position and gps_reader.latest_position.has_fix
                else None
            ),
            last_position=(
                gps_reader.latest_position.to_dict()
                if gps_reader and gps_reader.latest_position
                else None
            ),
        )
        return status.to_dict()

    @application.get("/api/config", tags=["System"])
    async def get_config():
        """Get current configuration (non-sensitive fields)."""
        return {
            "gps": {
                "gpsd_host": config["gps"]["gpsd_host"],
                "update_rate_hz": config["gps"]["update_rate_hz"],
                "device_name": config["gps"]["device_name"],
            },
            "zmq": {
                "bind_address": config["zmq"]["bind_address"],
                "topic": config["zmq"]["topic"],
            },
            "http": {
                "port": config["http"]["port"],
            },
        }

    # ─── WebSocket Endpoint ─────────────────────────────────────

    @application.websocket("/ws/stream")
    async def websocket_stream(websocket: WebSocket):
        """
        Real-time GPS data stream over WebSocket.

        Clients connect and receive JSON-encoded position updates
        at the configured rate (up to 25Hz).
        """
        await websocket.accept()
        client_host = websocket.client.host if websocket.client else "unknown"
        logger.info("WebSocket client connected: %s", client_host)
        ws_clients.add(websocket)

        try:
            while True:
                try:
                    data = await asyncio.wait_for(websocket.receive_text(), timeout=30.0)
                    if data == "ping":
                        await websocket.send_text("pong")
                except asyncio.TimeoutError:
                    try:
                        await websocket.send_text(json.dumps({"type": "heartbeat", "ts": time.time()}))
                    except Exception:
                        break
        except WebSocketDisconnect:
            pass
        except Exception:
            logger.debug("WebSocket error for %s", client_host, exc_info=True)
        finally:
            ws_clients.discard(websocket)
            logger.info("WebSocket client disconnected: %s", client_host)

    # ─── Static Files (Dashboard) ───────────────────────────────

    @application.get("/", include_in_schema=False)
    async def serve_dashboard():
        """Serve the GPS monitoring dashboard."""
        static_dir = PROJECT_ROOT / "static"
        index = static_dir / "index.html"
        if index.is_file():
            return FileResponse(index, media_type="text/html")
        return JSONResponse({"message": "GPS Streamer API — dashboard not found", "docs": "/docs"})

    # Mount static files
    static_dir = PROJECT_ROOT / "static"
    if static_dir.is_dir():
        application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

    return application

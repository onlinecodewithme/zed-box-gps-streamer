"""
GPS Streamer — Configuration Management

Loads configuration from YAML file with environment variable overrides.
Provides a validated, typed configuration for all components.
"""

from __future__ import annotations

import os
import logging
from pathlib import Path
from typing import Any

import yaml

logger = logging.getLogger("gps_streamer.config")

# Default configuration
DEFAULTS: dict[str, Any] = {
    "gps": {
        "gpsd_host": "127.0.0.1",
        "gpsd_port": 2947,
        "update_rate_hz": 25,
        "device_name": "ZED-F9P",
    },
    "zmq": {
        "bind_address": "tcp://*:5555",
        "topic": "gps.position",
        "hwm": 100,
    },
    "http": {
        "host": "0.0.0.0",
        "port": 8080,
        "cors_origins": [],
    },
    "logging": {
        "level": "INFO",
        "format": "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    },
}

# Environment variable → config path mapping
ENV_MAP: dict[str, tuple] = {
    "GPS_HOST": ("gps", "gpsd_host"),
    "GPS_PORT": ("gps", "gpsd_port", int),
    "GPS_UPDATE_RATE": ("gps", "update_rate_hz", int),
    "GPS_DEVICE_NAME": ("gps", "device_name"),
    "ZMQ_BIND": ("zmq", "bind_address"),
    "ZMQ_TOPIC": ("zmq", "topic"),
    "ZMQ_HWM": ("zmq", "hwm", int),
    "HTTP_HOST": ("http", "host"),
    "HTTP_PORT": ("http", "port", int),
    "LOG_LEVEL": ("logging", "level"),
}


def deep_merge(base: dict, override: dict) -> None:
    """Recursively merge override into base dict (in-place)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            deep_merge(base[key], value)
        else:
            base[key] = value


def load_config(config_path: str = "config/config.yaml") -> dict:
    """
    Load configuration with the following precedence (highest wins):
    1. Environment variables
    2. YAML config file
    3. Built-in defaults
    """
    import copy
    cfg = copy.deepcopy(DEFAULTS)

    # Load from YAML if the file exists
    path = Path(config_path)
    if path.is_file():
        logger.info("Loading configuration from %s", path)
        with open(path) as f:
            file_cfg = yaml.safe_load(f)
            if file_cfg:
                deep_merge(cfg, file_cfg)
    else:
        logger.info("No config file at %s, using defaults", path)

    # Apply environment variable overrides
    for env_key, spec in ENV_MAP.items():
        val = os.environ.get(env_key)
        if val is not None:
            section, key = spec[0], spec[1]
            converter = spec[2] if len(spec) > 2 else str
            try:
                cfg[section][key] = converter(val)
                logger.info("Config override: %s=%s", env_key, val)
            except (ValueError, TypeError) as exc:
                logger.warning("Invalid env var %s=%s: %s", env_key, val, exc)

    return cfg

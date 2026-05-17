"""
Edge Collector — Configuration & Settings
Loads from config.yaml (mounted at /app/config/config.yaml in Docker)
and allows env-var overrides for secrets.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import yaml
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


# ── Sub-models ────────────────────────────────────────────────────────────────

class EdgeSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    id: str = "edge-site-001"
    site_name: str = "Factory"


class MQTTSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    broker_host: str = "localhost"
    broker_port: int = 8883
    use_tls: bool = True
    ca_cert_path: Optional[str] = None
    username: str = ""
    password: str = ""          # injected via env MQTT_PASSWORD
    keepalive_seconds: int = 60
    reconnect_delay_seconds: int = 5


class PLCPrimary(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    protocol: str = "modbus_tcp"
    host: str = "127.0.0.1"
    port: int = 502
    timeout_ms: int = 3000
    # Ethernet/IP specific
    slot: int = 0


class PLCOpcUA(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    enabled: bool = False
    endpoint: str = "opc.tcp://localhost:4840"
    namespace: int = 2


class PLCModbus(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    enabled: bool = False
    host: str = "127.0.0.1"
    port: int = 502


class PLCSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    primary: PLCPrimary = PLCPrimary()
    opc_ua: PLCOpcUA = PLCOpcUA()
    modbus: PLCModbus = PLCModbus()


class BufferSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    db_path: str = "/app/data/edge_buffer.db"
    max_rows: int = 86400
    flush_batch_size: int = 100


class LoggingSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="allow")

    level: str = "INFO"
    file: str = "/app/data/edge.log"
    max_bytes: int = 10_485_760   # 10 MB
    backup_count: int = 3


# ── Root settings ─────────────────────────────────────────────────────────────

class Settings(BaseSettings):
    """
    Loaded once at startup from config.yaml.
    Secrets (passwords, tokens) are patched from environment variables
    after YAML load so they are never stored in the config file.
    """
    model_config = SettingsConfigDict(extra="allow", env_nested_delimiter="__")

    edge: EdgeSettings = EdgeSettings()
    mqtt: MQTTSettings = MQTTSettings()
    plc: PLCSettings = PLCSettings()
    buffer: BufferSettings = BufferSettings()
    logging: LoggingSettings = LoggingSettings()


def _env_bool(name: str) -> bool | None:
    raw = os.environ.get(name)
    if raw is None:
        return None
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def load_settings(config_path: str | Path | None = None) -> Settings:
    """
    Load settings from YAML file, then overlay Docker / shell environment.

    Priority (highest → lowest):
      1. Environment variables (EDGE_ID, MQTT_*, LOG_LEVEL)
      2. config.yaml values
      3. Pydantic defaults
    """
    if config_path is None:
        config_path = os.environ.get(
            "EDGE_CONFIG_PATH",
            "/app/config/config.yaml",
        )

    raw: dict = {}
    path = Path(config_path)
    if path.exists():
        with path.open() as f:
            raw = yaml.safe_load(f) or {}

    settings = Settings.model_validate(raw)

    # ── Overlay from environment (docker-compose.edge.yml) ───────────────────
    if edge_id := os.environ.get("EDGE_ID", "").strip():
        settings.edge.id = edge_id

    if host := os.environ.get("MQTT_BROKER_HOST", "").strip():
        settings.mqtt.broker_host = host

    if port := os.environ.get("MQTT_BROKER_PORT", "").strip():
        settings.mqtt.broker_port = int(port)

    if username := os.environ.get("MQTT_USERNAME", "").strip():
        settings.mqtt.username = username

    if password := os.environ.get("MQTT_PASSWORD", ""):
        settings.mqtt.password = password

    if ca_cert := os.environ.get("MQTT_CA_CERT_PATH", "").strip():
        settings.mqtt.ca_cert_path = ca_cert

    use_tls = _env_bool("MQTT_USE_TLS")
    if use_tls is not None:
        settings.mqtt.use_tls = use_tls

    if level := os.environ.get("LOG_LEVEL", "").strip():
        settings.logging.level = level

    return settings

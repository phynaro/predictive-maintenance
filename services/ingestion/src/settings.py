"""Ingestion service — environment-based configuration."""

from __future__ import annotations

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # MQTT broker — internal plain MQTT on 1883 only (ignore edge .env MQTT_BROKER_*).
    mqtt_broker_host: str = Field(default="mqtt", validation_alias="MQTT_INTERNAL_HOST")
    mqtt_broker_port: int = Field(default=1883, validation_alias="MQTT_INTERNAL_PORT")
    mqtt_use_tls: bool = Field(default=False, validation_alias="MQTT_USE_TLS")
    mqtt_ca_cert_path: str = Field(default="/app/certs/ca.crt", validation_alias="MQTT_CA_CERT_PATH")
    mqtt_username: str = Field(default="", validation_alias="MQTT_USERNAME")
    mqtt_password: str = Field(default="", validation_alias="MQTT_PASSWORD")
    mqtt_client_id: str = Field(default="ingestion-service", validation_alias="MQTT_CLIENT_ID")
    mqtt_keepalive:   int  = 60

    # InfluxDB — must match API INFLUXDB_BUCKET_RAW / docker init bucket name
    influxdb_url:    str = Field(default="http://influxdb:8086", validation_alias="INFLUXDB_URL")
    influxdb_token:  str = Field(default="", validation_alias="INFLUXDB_ADMIN_TOKEN")
    influxdb_org:    str = Field(default="predictive", validation_alias="INFLUXDB_ORG")
    influxdb_bucket: str = Field(default="sensor_readings_raw", validation_alias="INFLUXDB_BUCKET_RAW")

    # Ingestion behaviour
    influx_batch_size:    int   = 500    # line protocol points per write
    influx_flush_interval: float = 1.0   # seconds — max latency to InfluxDB


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

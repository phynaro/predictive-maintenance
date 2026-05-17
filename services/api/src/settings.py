"""API service — environment-based configuration."""

from __future__ import annotations

from pydantic import AliasChoices, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # ── PostgreSQL ────────────────────────────────────────────────────────────
    postgres_url:      str | None = Field(default=None, validation_alias="POSTGRES_URL")
    postgres_host:     str = Field(default="postgres", validation_alias="POSTGRES_HOST")
    postgres_port:     int = Field(default=5432, validation_alias="POSTGRES_PORT")
    postgres_db:       str = Field(default="predictive_maintenance", validation_alias="POSTGRES_DB")
    postgres_user:     str = Field(default="pm_user", validation_alias="POSTGRES_USER")
    postgres_password: str = Field(default="", validation_alias="POSTGRES_PASSWORD")

    @property
    def database_url(self) -> str:
        if self.postgres_url:
            url = self.postgres_url
            if url.startswith("postgresql://"):
                return url.replace("postgresql://", "postgresql+asyncpg://", 1)
            return url
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    # ── InfluxDB ──────────────────────────────────────────────────────────────
    influxdb_url:         str = Field(default="http://influxdb:8086", validation_alias="INFLUXDB_URL")
    influxdb_token:       str = Field(default="", validation_alias="INFLUXDB_ADMIN_TOKEN")
    influxdb_org:         str = Field(default="integra", validation_alias="INFLUXDB_ORG")
    influxdb_bucket:      str = Field(default="sensor_readings_raw", validation_alias="INFLUXDB_BUCKET_RAW")
    influxdb_bucket_1m:   str = Field(default="sensor_readings_1m", validation_alias="INFLUXDB_BUCKET_1M")
    influxdb_bucket_1h:   str = Field(default="sensor_readings_1h", validation_alias="INFLUXDB_BUCKET_1H")

    # ── MQTT broker ───────────────────────────────────────────────────────────
    mqtt_broker_host: str = Field(
        default="mqtt",
        validation_alias=AliasChoices("MQTT_INTERNAL_HOST", "MQTT_HOST", "MQTT_BROKER_HOST"),
    )
    mqtt_broker_port: int = Field(
        default=1883,
        validation_alias=AliasChoices("MQTT_INTERNAL_PORT", "MQTT_PORT", "MQTT_BROKER_PORT"),
    )
    mqtt_use_tls:      bool = Field(default=False, validation_alias="MQTT_USE_TLS")
    mqtt_ca_cert_path: str  = Field(default="/app/certs/ca.crt", validation_alias="MQTT_CA_CERT_PATH")
    mqtt_username:     str  = Field(default="", validation_alias="MQTT_USERNAME")
    mqtt_password:     str  = Field(default="", validation_alias="MQTT_PASSWORD")
    mqtt_client_id:    str  = Field(default="api-service", validation_alias="MQTT_CLIENT_ID")

    # ── Auth ──────────────────────────────────────────────────────────────────
    secret_key:                    str = Field(default="change-me-in-production", validation_alias="SECRET_KEY")
    algorithm:                     str = "HS256"
    access_token_expire_minutes:   int = 60 * 24

    # ── App ───────────────────────────────────────────────────────────────────
    allowed_origins: str = Field(
        default="http://localhost:3000,https://localhost",
        validation_alias=AliasChoices("ALLOWED_ORIGINS", "CORS_ORIGINS"),
    )
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")

    @property
    def cors_origins(self) -> list[str]:
        return [origin.strip() for origin in self.allowed_origins.split(",") if origin.strip()]


_settings: Settings | None = None


def get_settings() -> Settings:
    global _settings
    if _settings is None:
        _settings = Settings()
    return _settings

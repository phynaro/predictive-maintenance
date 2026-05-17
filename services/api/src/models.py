"""
SQLAlchemy ORM models — mirrors the existing PostgreSQL schema in 001_schema.sql.
Only the tables needed for Phase 1 are defined here.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship, validates

from .database import Base


# ── Sites ─────────────────────────────────────────────────────────────────────

class Site(Base):
    __tablename__ = "sites"

    id:         Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name:       Mapped[str]       = mapped_column(String(200), nullable=False)
    location:   Mapped[str | None] = mapped_column(String(300))
    timezone:   Mapped[str]       = mapped_column(String(50), nullable=False, default="Asia/Bangkok")
    edge_id:    Mapped[str]       = mapped_column(String(100), unique=True, nullable=False)
    is_active:  Mapped[bool]      = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices: Mapped[list["Device"]] = relationship("Device", back_populates="site", lazy="select")


# ── Edge status ───────────────────────────────────────────────────────────────

class EdgeStatus(Base):
    __tablename__ = "edge_status"

    edge_id:                Mapped[str] = mapped_column(String(100), primary_key=True)
    site_id:                Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE")
    )
    last_seen_at:           Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    applied_config_version: Mapped[int | None] = mapped_column(Integer)
    mqtt_client_id:         Mapped[str | None] = mapped_column(String(200))
    ip_address:             Mapped[str | None] = mapped_column(INET)
    software_version:       Mapped[str | None] = mapped_column(String(50))
    status:                 Mapped[str] = mapped_column(String(20), default="unknown")


# ── Device types ──────────────────────────────────────────────────────────────

class DeviceType(Base):
    __tablename__ = "device_types"

    id:          Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name:        Mapped[str]       = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    created_at:  Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices:    Mapped[list["Device"]] = relationship("Device", back_populates="device_type")
    parameters: Mapped[list["DeviceTypeParameter"]] = relationship(
        "DeviceTypeParameter", back_populates="device_type"
    )


# ── Parameter templates ───────────────────────────────────────────────────────

class ParameterTemplate(Base):
    __tablename__ = "parameter_templates"

    id:            Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    logical_name:  Mapped[str]       = mapped_column(String(100), unique=True, nullable=False)
    display_name:  Mapped[str]       = mapped_column(String(200), nullable=False)
    category:      Mapped[str]       = mapped_column(String(50), nullable=False)
    default_unit:  Mapped[str | None] = mapped_column(String(30))
    tier:          Mapped[str]       = mapped_column(String(20), nullable=False)
    default_min:   Mapped[float | None] = mapped_column(Float)
    default_max:   Mapped[float | None] = mapped_column(Float)
    is_ml_feature: Mapped[bool]      = mapped_column(Boolean, nullable=False, default=True)
    is_derived:    Mapped[bool]      = mapped_column(Boolean, nullable=False, default=False)
    ml_priority:   Mapped[int | None] = mapped_column(Integer)
    description:   Mapped[str | None] = mapped_column(Text)
    created_at:    Mapped[datetime | None] = mapped_column(DateTime(timezone=True), server_default=func.now())


# ── Device type → parameter template mapping ──────────────────────────────────

class DeviceTypeParameter(Base):
    __tablename__ = "device_type_parameters"

    device_type_id:        Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device_types.id", ondelete="CASCADE"), primary_key=True
    )
    parameter_template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parameter_templates.id", ondelete="CASCADE"), primary_key=True
    )
    tier_override:         Mapped[str | None] = mapped_column(String(20))

    device_type: Mapped["DeviceType"] = relationship("DeviceType", back_populates="parameters")
    template:    Mapped["ParameterTemplate"] = relationship("ParameterTemplate")


# ── PLC Connections ───────────────────────────────────────────────────────────

class PlcConnection(Base):
    """
    One row per physical PLC (or communication endpoint) at a site.
    Multiple devices can share the same PlcConnection.
    """
    __tablename__ = "plc_connections"

    id:          Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id:     Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    name:        Mapped[str]       = mapped_column(String(200), nullable=False)
    protocol:    Mapped[str]       = mapped_column(String(20), nullable=False)
    host:        Mapped[str]       = mapped_column(INET, nullable=False)
    port:        Mapped[int]       = mapped_column(Integer, nullable=False, default=502)
    unit_id:     Mapped[int]       = mapped_column(Integer, nullable=False, default=1)
    timeout_ms:  Mapped[int]       = mapped_column(Integer, nullable=False, default=3000)
    retry_count: Mapped[int]       = mapped_column(Integer, nullable=False, default=3)
    is_active:   Mapped[bool]      = mapped_column(Boolean, nullable=False, default=True)
    created_at:  Mapped[datetime]  = mapped_column(DateTime(timezone=True), server_default=func.now())

    devices: Mapped[list["Device"]] = relationship("Device", back_populates="plc_connection")

    @validates("protocol")
    def validate_protocol(self, _key: str, value: str) -> str:
        allowed = {"modbus_tcp", "ethernet_ip", "opc_ua"}
        if value not in allowed:
            raise ValueError(f"protocol must be one of {allowed}, got {value!r}")
        return value


# ── Devices ───────────────────────────────────────────────────────────────────

class Device(Base):
    __tablename__ = "devices"

    id:                    Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    site_id:               Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sites.id", ondelete="CASCADE"), nullable=False
    )
    device_type_id:        Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device_types.id")
    )
    plc_connection_id:     Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("plc_connections.id", ondelete="SET NULL")
    )
    name:                  Mapped[str] = mapped_column(String(200), nullable=False)
    description:           Mapped[str | None] = mapped_column(Text)
    location_in_plant:     Mapped[str | None] = mapped_column(String(200))
    poll_interval_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    metadata_:             Mapped[dict] = mapped_column("metadata", JSONB, nullable=False, default=dict)
    custom_metadata_:      Mapped[dict] = mapped_column("custom_metadata", JSONB, nullable=False, default=dict)
    config_version:        Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    is_active:             Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at:            Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at:            Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    site:           Mapped["Site"] = relationship("Site", back_populates="devices")
    device_type:    Mapped["DeviceType | None"] = relationship("DeviceType", back_populates="devices")
    plc_connection: Mapped["PlcConnection | None"] = relationship("PlcConnection", back_populates="devices")
    parameters:     Mapped[list["DeviceParameter"]] = relationship(
        "DeviceParameter", back_populates="device", cascade="all, delete-orphan"
    )
    health: Mapped["DeviceHealthSnapshot | None"] = relationship(
        "DeviceHealthSnapshot", back_populates="device", uselist=False
    )
    applied_template_rows: Mapped[list["DeviceAppliedTemplate"]] = relationship(
        "DeviceAppliedTemplate",
        cascade="all, delete-orphan",
        lazy="select",
    )


# ── Device parameters ─────────────────────────────────────────────────────────

class DeviceParameter(Base):
    __tablename__ = "device_parameters"

    id:                    Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    device_id:             Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    parameter_template_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("parameter_templates.id")
    )
    custom_logical_name:   Mapped[str | None] = mapped_column(String(100))
    display_name:          Mapped[str] = mapped_column(String(200), nullable=False)
    plc_tag_path:          Mapped[str | None] = mapped_column(String(500))
    unit:                  Mapped[str | None] = mapped_column(String(30))
    scaling_factor:        Mapped[float] = mapped_column(Float, nullable=False, default=1.0)
    offset_value:          Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    alert_min:             Mapped[float | None] = mapped_column(Float)
    alert_max:             Mapped[float | None] = mapped_column(Float)
    tier:                  Mapped[str] = mapped_column(String(20), nullable=False, default="recommended")
    is_active:             Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_ml_feature:         Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_derived:            Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_static:             Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    static_value:          Mapped[float | None] = mapped_column(Float)
    log_to_influx:         Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at:            Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at:            Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    device:   Mapped["Device"] = relationship("Device", back_populates="parameters")
    template: Mapped["ParameterTemplate | None"] = relationship("ParameterTemplate")

    @property
    def logical_name(self) -> str:
        if self.custom_logical_name:
            return self.custom_logical_name
        if self.template is not None:
            return self.template.logical_name
        return ""

    @property
    def category(self) -> str | None:
        if self.template is not None:
            return self.template.category
        return "custom"


# ── Device health snapshot ────────────────────────────────────────────────────

class DeviceHealthSnapshot(Base):
    __tablename__ = "device_health_snapshots"

    device_id:       Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    health_score:    Mapped[float | None] = mapped_column(Float)
    anomaly_score:   Mapped[float | None] = mapped_column(Float)
    last_reading_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status:          Mapped[str] = mapped_column(String(20), default="unknown")
    updated_at:      Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    device: Mapped["Device"] = relationship("Device", back_populates="health")


# ── Metadata Templates ────────────────────────────────────────────────────────

class MetadataTemplate(Base):
    __tablename__ = "metadata_templates"

    id:          Mapped[uuid.UUID]       = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name:        Mapped[str]             = mapped_column(String(200), unique=True, nullable=False)
    description: Mapped[str | None]      = mapped_column(Text)
    is_global:   Mapped[bool]            = mapped_column(Boolean, nullable=False, default=False)
    is_system:   Mapped[bool]            = mapped_column(Boolean, nullable=False, default=False)
    created_at:  Mapped[datetime]        = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at:  Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    fields: Mapped[list["MetadataTemplateField"]] = relationship(
        "MetadataTemplateField",
        back_populates="template",
        cascade="all, delete-orphan",
        order_by="MetadataTemplateField.display_order",
    )


class MetadataTemplateField(Base):
    __tablename__ = "metadata_template_fields"

    id:                Mapped[uuid.UUID]  = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_id:       Mapped[uuid.UUID]  = mapped_column(
        UUID(as_uuid=True), ForeignKey("metadata_templates.id", ondelete="CASCADE"), nullable=False
    )
    key:               Mapped[str]        = mapped_column(String(100), nullable=False)
    label:             Mapped[str]        = mapped_column(String(200), nullable=False)
    data_type:         Mapped[str]        = mapped_column(String(20), nullable=False)
    unit:              Mapped[str | None] = mapped_column(String(30))
    is_mandatory_hint: Mapped[bool]       = mapped_column(Boolean, nullable=False, default=False)
    display_order:     Mapped[int]        = mapped_column(Integer, nullable=False, default=0)
    group_label:       Mapped[str | None] = mapped_column(String(100))
    created_at:        Mapped[datetime]   = mapped_column(DateTime(timezone=True), server_default=func.now())

    template: Mapped["MetadataTemplate"] = relationship("MetadataTemplate", back_populates="fields")


class DeviceTypeDefaultTemplate(Base):
    __tablename__ = "device_type_default_templates"

    device_type_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device_types.id", ondelete="CASCADE"), primary_key=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("metadata_templates.id", ondelete="CASCADE"), primary_key=True
    )

    template: Mapped["MetadataTemplate"] = relationship("MetadataTemplate")


class DeviceAppliedTemplate(Base):
    __tablename__ = "device_applied_templates"

    device_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("metadata_templates.id", ondelete="CASCADE"), primary_key=True
    )
    applied_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    template: Mapped["MetadataTemplate"] = relationship(
        "MetadataTemplate",
        lazy="joined",
    )


# ── Alert rules ───────────────────────────────────────────────────────────────

class AlertRule(Base):
    __tablename__ = "alert_rules"

    id:               Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    device_id:        Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False
    )
    parameter_id:     Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("device_parameters.id", ondelete="CASCADE")
    )
    name:             Mapped[str] = mapped_column(String(150), nullable=False)
    rule_type:        Mapped[str] = mapped_column(String(30), nullable=False)
    threshold_value:  Mapped[float | None] = mapped_column(Float)
    is_active:        Mapped[bool] = mapped_column(Boolean, default=True)
    cooldown_minutes: Mapped[int] = mapped_column(Integer, default=30)
    created_at:       Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at:       Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    device:    Mapped["Device"] = relationship("Device")
    parameter: Mapped["DeviceParameter | None"] = relationship("DeviceParameter")

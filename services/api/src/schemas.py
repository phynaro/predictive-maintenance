"""
Pydantic request / response schemas for the API.
All UUIDs are str in responses (JSON-friendly).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ── Shared ────────────────────────────────────────────────────────────────────

class OrmBase(BaseModel):
    model_config = ConfigDict(from_attributes=True)


def _rated_current_from_metadata(metadata: dict | None) -> float | None:
    if not metadata:
        return None
    val = metadata.get("rated_current_a")
    return float(val) if val is not None else None


# ── Sites ─────────────────────────────────────────────────────────────────────

class SiteCreate(BaseModel):
    name:     str = Field(..., min_length=1)
    edge_id:  str = Field(..., description="MQTT client ID for the edge device, e.g. edge-site-001")
    timezone: str = "Asia/Bangkok"
    address:  Optional[str] = None


class SiteResponse(OrmBase):
    id:         uuid.UUID
    name:       str
    timezone:   str
    edge_id:    str
    is_active:  bool = True
    address:    Optional[str] = None
    created_at: datetime

    @model_validator(mode="before")
    @classmethod
    def map_from_orm(cls, data: Any) -> Any:
        if hasattr(data, "location"):
            return {
                "id": data.id,
                "name": data.name,
                "timezone": data.timezone,
                "edge_id": data.edge_id,
                "is_active": data.is_active,
                "created_at": data.created_at,
                "address": data.location,
            }
        return data


class EdgeShim(BaseModel):
    """Backward-compatible shape for clients expecting site.edges[].edge_id."""
    edge_id:   str
    is_active: bool = True


class SiteDetailResponse(SiteResponse):
    edges: list[EdgeShim] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def map_detail_from_orm(cls, data: Any) -> Any:
        if hasattr(data, "location"):
            return {
                "id": data.id,
                "name": data.name,
                "timezone": data.timezone,
                "edge_id": data.edge_id,
                "is_active": data.is_active,
                "created_at": data.created_at,
                "address": data.location,
                "edges": [{"edge_id": data.edge_id, "is_active": data.is_active}],
            }
        return data


# ── PLC Connections ───────────────────────────────────────────────────────────

class PlcConnectionCreate(BaseModel):
    site_id:     uuid.UUID
    name:        str = Field(..., min_length=1, description="Human-readable label, e.g. 'Main Panel PLC-01'")
    protocol:    str = Field(..., description="modbus_tcp | ethernet_ip | opc_ua")
    host:        str = Field(..., description="IPv4/IPv6 address or hostname of the PLC")
    port:        int = Field(default=502, ge=1, le=65535)
    unit_id:     int = Field(default=1, ge=0, le=255, description="Modbus slave ID / EIP instance")
    timeout_ms:  int = Field(default=3000, ge=100, le=30000)
    retry_count: int = Field(default=3, ge=0, le=10)

    @field_validator("protocol")
    @classmethod
    def validate_protocol(cls, v: str) -> str:
        allowed = {"modbus_tcp", "ethernet_ip", "opc_ua"}
        if v not in allowed:
            raise ValueError(f"protocol must be one of {allowed}")
        return v


class PlcConnectionUpdate(BaseModel):
    name:        Optional[str] = None
    host:        Optional[str] = None
    port:        Optional[int] = Field(default=None, ge=1, le=65535)
    unit_id:     Optional[int] = Field(default=None, ge=0, le=255)
    timeout_ms:  Optional[int] = Field(default=None, ge=100, le=30000)
    retry_count: Optional[int] = Field(default=None, ge=0, le=10)
    is_active:   Optional[bool] = None


class PlcConnectionResponse(OrmBase):
    id:          uuid.UUID
    site_id:     uuid.UUID
    name:        str
    protocol:    str
    host:        str
    port:        int
    unit_id:     int
    timeout_ms:  int
    retry_count: int
    is_active:   bool
    created_at:  datetime

    @model_validator(mode="before")
    @classmethod
    def coerce_host(cls, data: Any) -> Any:
        # SQLAlchemy returns INET as a string on some drivers; ensure it's a str
        if hasattr(data, "host"):
            return {
                "id":          data.id,
                "site_id":     data.site_id,
                "name":        data.name,
                "protocol":    data.protocol,
                "host":        str(data.host),
                "port":        data.port,
                "unit_id":     data.unit_id,
                "timeout_ms":  data.timeout_ms,
                "retry_count": data.retry_count,
                "is_active":   data.is_active,
                "created_at":  data.created_at,
            }
        return data


# ── Device types ──────────────────────────────────────────────────────────────

class DeviceTypeResponse(OrmBase):
    id:          uuid.UUID
    name:        str
    description: Optional[str]


# ── Parameter templates ───────────────────────────────────────────────────────

class ParameterTemplateResponse(OrmBase):
    id:            uuid.UUID
    logical_name:  str
    display_name:  str
    category:      Optional[str]
    default_unit:  Optional[str]
    tier:          str
    is_ml_feature: bool
    is_derived:    bool
    description:   Optional[str]


# ── Devices ───────────────────────────────────────────────────────────────────

class DeviceCreate(BaseModel):
    site_id:               uuid.UUID
    device_type_id:        Optional[uuid.UUID] = Field(
        default=None,
        description="Omit to create a blank custom device with no seeded parameters",
    )
    plc_connection_id:     Optional[uuid.UUID] = Field(
        default=None,
        description="FK to plc_connections.id — which PLC this device is wired to",
    )
    name:                  str = Field(..., min_length=1)
    description:           Optional[str] = None
    location:              Optional[str] = None
    rated_current:         Optional[float] = None
    poll_interval_seconds: int = Field(default=10, ge=1, le=3600)
    metadata:              dict[str, Any] = {}
    custom_metadata:       dict[str, Any] = {}


class DeviceUpdate(BaseModel):
    plc_connection_id:     Optional[uuid.UUID] = Field(
        default=None,
        description="Reassign device to a different PLC connection",
    )
    name:                  Optional[str] = None
    description:           Optional[str] = None
    location:              Optional[str] = None
    rated_current:         Optional[float] = None
    poll_interval_seconds: Optional[int] = Field(default=None, ge=1, le=3600)
    is_active:             Optional[bool] = None
    metadata:              Optional[dict[str, Any]] = None
    custom_metadata:       Optional[dict[str, Any]] = None


class DeviceParameterSummary(OrmBase):
    id:             uuid.UUID
    logical_name:   str
    display_name:   str
    category:       Optional[str] = None
    plc_tag_path:   Optional[str]
    unit:           Optional[str]
    scaling_factor: float
    offset_value:   float
    tier:           str
    is_ml_feature:  bool
    is_derived:     bool
    is_active:      bool
    is_static:      bool = False
    static_value:   Optional[float] = None
    log_to_influx:  bool = True


class DeviceResponse(OrmBase):
    id:                    uuid.UUID
    site_id:               uuid.UUID
    device_type_id:        Optional[uuid.UUID] = None
    plc_connection_id:     Optional[uuid.UUID] = None
    name:                  str
    description:           Optional[str]
    location:              Optional[str] = None
    rated_current:         Optional[float] = None
    config_version:        int
    poll_interval_seconds: int
    is_active:             bool
    created_at:            datetime
    # Convenience: echo back the connection's protocol so callers don't need
    # a separate lookup just to know how to talk to this device.
    plc_protocol:          Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def map_from_orm(cls, data: Any) -> Any:
        if hasattr(data, "location_in_plant"):
            conn = getattr(data, "plc_connection", None)
            return {
                "id":                    data.id,
                "site_id":               data.site_id,
                "device_type_id":        data.device_type_id,
                "plc_connection_id":     data.plc_connection_id,
                "name":                  data.name,
                "description":           data.description,
                "location":              data.location_in_plant,
                "rated_current":         _rated_current_from_metadata(data.metadata_),
                "config_version":        data.config_version,
                "poll_interval_seconds": data.poll_interval_seconds,
                "is_active":             data.is_active,
                "plc_protocol":          conn.protocol if conn else None,
                "created_at":            data.created_at,
            }
        return data


class DeviceDetailResponse(DeviceResponse):
    parameters:        list[DeviceParameterSummary]   = []
    plc_connection:    Optional[PlcConnectionResponse] = None
    applied_templates: list[AppliedTemplateWithValues] = []
    custom_metadata:   dict[str, Any]                  = {}

    @model_validator(mode="before")
    @classmethod
    def map_detail_from_orm(cls, data: Any) -> Any:
        if hasattr(data, "location_in_plant"):
            mapped = DeviceResponse.map_from_orm(data)
            if isinstance(mapped, dict):
                mapped["parameters"]     = list(getattr(data, "parameters", []) or [])
                mapped["plc_connection"] = getattr(data, "plc_connection", None)

                meta = dict(getattr(data, "metadata_", None) or {})
                rows = getattr(data, "applied_template_rows", []) or []
                mapped["applied_templates"] = [
                    _build_applied_template_with_values(row.template, meta)
                    for row in rows
                    if row.template is not None
                ]
                mapped["custom_metadata"] = dict(getattr(data, "custom_metadata_", None) or {})
            return mapped
        return data


# ── Device parameters ─────────────────────────────────────────────────────────

class ParameterTagUpdate(BaseModel):
    """Patch a device parameter (PLC mapping, unit, kind, alerts)."""
    display_name:   Optional[str]   = None
    plc_tag_path:   Optional[str]   = None
    unit:           Optional[str]   = None
    scaling_factor: Optional[float] = None
    offset_value:   Optional[float] = None
    alert_min:      Optional[float] = None
    alert_max:      Optional[float] = None
    is_active:      Optional[bool]  = None
    is_ml_feature:  Optional[bool]  = None
    is_static:      Optional[bool]  = None
    static_value:   Optional[float] = None
    log_to_influx:  Optional[bool]  = None


class CustomParameterCreate(BaseModel):
    """Add a user-defined (custom tier) parameter to a device."""
    logical_name:   str
    display_name:   str
    category:       str = "custom"
    plc_tag_path:   Optional[str] = None
    unit:           Optional[str] = None
    scaling_factor: float = 1.0
    offset_value:   float = 0.0
    alert_min:      Optional[float] = None
    alert_max:      Optional[float] = None
    is_ml_feature:  bool = False
    is_static:      bool = False
    static_value:   Optional[float] = None
    log_to_influx:  bool = True


class DeviceParameterResponse(OrmBase):
    id:             uuid.UUID
    device_id:      uuid.UUID
    logical_name:   str
    display_name:   str
    category:       Optional[str] = None
    plc_tag_path:   Optional[str]
    unit:           Optional[str]
    scaling_factor: float
    offset_value:   float
    alert_min:      Optional[float]
    alert_max:      Optional[float]
    tier:           str
    is_ml_feature:  bool
    is_derived:     bool
    is_active:      bool
    is_static:      bool = False
    static_value:   Optional[float] = None
    log_to_influx:  bool = True
    updated_at:     datetime

    @model_validator(mode="before")
    @classmethod
    def map_from_orm(cls, data: Any) -> Any:
        if hasattr(data, "custom_logical_name"):
            return {
                "id": data.id,
                "device_id": data.device_id,
                "logical_name": data.logical_name,
                "display_name": data.display_name,
                "category": data.category,
                "plc_tag_path": data.plc_tag_path,
                "unit": data.unit,
                "scaling_factor": data.scaling_factor,
                "offset_value": data.offset_value,
                "alert_min": data.alert_min,
                "alert_max": data.alert_max,
                "tier": data.tier,
                "is_ml_feature": data.is_ml_feature,
                "is_derived": data.is_derived,
                "is_active": data.is_active,
                "is_static": data.is_static,
                "static_value": data.static_value,
                "log_to_influx": data.log_to_influx,
                "updated_at": data.updated_at,
            }
        return data


# ── Metadata Templates ────────────────────────────────────────────────────────

class MetadataTemplateFieldCreate(BaseModel):
    key:               str           = Field(..., min_length=1, max_length=100)
    label:             str           = Field(..., min_length=1)
    data_type:         str
    unit:              Optional[str] = None
    is_mandatory_hint: bool          = False
    display_order:     int           = 0
    group_label:       Optional[str] = None

    @field_validator("data_type")
    @classmethod
    def validate_data_type(cls, v: str) -> str:
        allowed = {"string", "number", "date", "boolean", "text"}
        if v not in allowed:
            raise ValueError(f"data_type must be one of {sorted(allowed)}")
        return v


class MetadataTemplateFieldUpdate(BaseModel):
    label:             Optional[str]  = None
    unit:              Optional[str]  = None
    is_mandatory_hint: Optional[bool] = None
    display_order:     Optional[int]  = None
    group_label:       Optional[str]  = None


class MetadataTemplateFieldResponse(OrmBase):
    id:                uuid.UUID
    template_id:       uuid.UUID
    key:               str
    label:             str
    data_type:         str
    unit:              Optional[str]
    is_mandatory_hint: bool
    display_order:     int
    group_label:       Optional[str]
    created_at:        datetime


class MetadataTemplateCreate(BaseModel):
    name:        str           = Field(..., min_length=1)
    description: Optional[str] = None
    is_global:   bool          = False


class MetadataTemplateUpdate(BaseModel):
    name:        Optional[str] = None
    description: Optional[str] = None


class MetadataTemplateResponse(OrmBase):
    id:          uuid.UUID
    name:        str
    description: Optional[str]
    is_global:   bool
    is_system:   bool
    created_at:  datetime
    deleted_at:  Optional[datetime] = None
    fields:      list[MetadataTemplateFieldResponse] = []


class DeleteTemplateBody(BaseModel):
    wipe_values: bool = Field(
        False,
        description="If true, remove this template's field keys from devices.metadata for all bound devices.",
    )


class ApplyTemplateBody(BaseModel):
    template_id: uuid.UUID


class AppliedTemplateFieldWithValue(BaseModel):
    key:               str
    label:             str
    data_type:         str
    unit:              Optional[str]
    is_mandatory_hint: bool
    display_order:     int
    group_label:       Optional[str]
    value:             Optional[Any] = None


class AppliedTemplateWithValues(BaseModel):
    id:        uuid.UUID
    name:      str
    is_global: bool
    is_system: bool
    fields:    list[AppliedTemplateFieldWithValue]


def _build_applied_template_with_values(
    template: Any, metadata: dict[str, Any]
) -> dict[str, Any]:
    """Merge a MetadataTemplate ORM object with stored values from devices.metadata."""
    return {
        "id":        template.id,
        "name":      template.name,
        "is_global": template.is_global,
        "is_system": template.is_system,
        "fields": [
            {
                "key":               f.key,
                "label":             f.label,
                "data_type":         f.data_type,
                "unit":              f.unit,
                "is_mandatory_hint": f.is_mandatory_hint,
                "display_order":     f.display_order,
                "group_label":       f.group_label,
                "value":             metadata.get(f.key),
            }
            for f in sorted(template.fields, key=lambda x: x.display_order)
        ],
    }


# ── Readings (InfluxDB) ───────────────────────────────────────────────────────

class ReadingPoint(BaseModel):
    ts:    datetime
    value: float


class ParameterReadings(BaseModel):
    device_id:    str
    parameter_id: str
    logical_name: str
    unit:         Optional[str]
    points:       list[ReadingPoint]


# ── Alert rules ───────────────────────────────────────────────────────────────

class AlertRuleCreate(BaseModel):
    device_id:        uuid.UUID
    parameter_id:     Optional[uuid.UUID] = None
    name:             str
    rule_type:        str
    threshold_value:  Optional[float] = None
    cooldown_minutes: int = 30


class AlertRuleResponse(OrmBase):
    id:               uuid.UUID
    device_id:        uuid.UUID
    parameter_id:     Optional[uuid.UUID]
    name:             str
    rule_type:        str
    threshold_value:  Optional[float]
    is_active:        bool
    cooldown_minutes: int
    created_at:       datetime


# ── Health snapshot ───────────────────────────────────────────────────────────

class HealthSnapshotResponse(OrmBase):
    device_id:       uuid.UUID
    health_score:    Optional[float]
    anomaly_score:   Optional[float]
    last_reading_at: Optional[datetime]
    status:          str
    updated_at:      datetime


# ── Config push ───────────────────────────────────────────────────────────────

class ConfigPushResponse(BaseModel):
    edge_id:          str
    config_version:   int
    connection_count: int = 0
    device_count:     int
    param_count:      int
    published:        bool = True
    message:          str = "Config published to edge"


# ── Edge status ───────────────────────────────────────────────────────────────

class PlcConnectionStatus(BaseModel):
    connection_id: str
    is_connected:  bool


class EdgeStatusResponse(BaseModel):
    edge_id:                 str
    status:                  str           # "online" | "offline" | "unknown"
    last_seen_at:            Optional[datetime]
    is_stale:                bool
    applied_config_version:  Optional[int]
    active_devices:          Optional[int]
    connected_plcs:          Optional[int]
    plc_statuses:            list[PlcConnectionStatus] = []


# ── Connection test ───────────────────────────────────────────────────────────

class ConnectionTestAccepted(BaseModel):
    test_id: str
    status: str = "pending"


class ConnectionTestResult(BaseModel):
    test_id: str
    status: str                   # "pending" | "ok" | "failed" | "timeout"
    icmp_ok: Optional[bool] = None
    tcp_ok: Optional[bool] = None
    latency_ms: Optional[float] = None
    error: Optional[str] = None

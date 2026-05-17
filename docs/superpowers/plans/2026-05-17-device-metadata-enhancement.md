# Device Metadata Enhancement — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add template-driven structured metadata (mandatory hint fields) and unlimited free-form custom metadata to devices, with full CRUD API for managing templates.

**Architecture:** Four new PostgreSQL tables define metadata templates and their device associations. Field definitions live in `metadata_template_fields`; actual values stay in the existing `devices.metadata` JSONB plus a new `devices.custom_metadata` JSONB column. The API merges definition + value at read time so the frontend gets a fully-typed, labeled, ordered field list. System templates are seeded at DB init; user-created templates are managed via a new `/metadata-templates` router.

**Tech Stack:** PostgreSQL (JSONB, UUID), SQLAlchemy async ORM, FastAPI, Pydantic v2, asyncio background tasks

**Spec:** `docs/superpowers/specs/2026-05-17-device-metadata-design.md`

**Scope:** Backend API only. Frontend Type Management UI is a follow-on plan.

---

## File Map

| Action | File | Responsibility |
|--------|------|---------------|
| Create | `database/postgres/005_metadata_templates.sql` | New tables + seed data |
| Modify | `services/api/src/models.py` | 4 new ORM models + Device relationship |
| Modify | `services/api/src/schemas.py` | New Pydantic schemas + updated DeviceDetailResponse |
| Create | `services/api/src/routers/metadata_templates.py` | Template + field CRUD endpoints |
| Modify | `services/api/src/routers/devices.py` | Applied-template endpoints + auto-apply on create |
| Modify | `services/api/src/main.py` | Register new router |
| Create | `services/api/tests/test_metadata_templates.py` | Schema validation + helper unit tests |

---

## Task 1: Database Migration

**Files:**
- Create: `database/postgres/005_metadata_templates.sql`

- [ ] **Step 1: Create the migration file**

```sql
-- database/postgres/005_metadata_templates.sql
-- =============================================================================
-- Metadata Templates — schema + seed data
-- =============================================================================

CREATE TABLE metadata_templates (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(200) NOT NULL UNIQUE,
    description TEXT,
    is_global   BOOLEAN      NOT NULL DEFAULT FALSE,
    is_system   BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    deleted_at  TIMESTAMPTZ  DEFAULT NULL
);

COMMENT ON TABLE metadata_templates IS
    'Named groups of metadata fields. is_global=TRUE auto-applies to every device. is_system=TRUE means seeded, cannot be hard-deleted.';

CREATE TABLE metadata_template_fields (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id       UUID         NOT NULL REFERENCES metadata_templates(id) ON DELETE CASCADE,
    key               VARCHAR(100) NOT NULL,
    label             VARCHAR(200) NOT NULL,
    data_type         VARCHAR(20)  NOT NULL
                      CHECK (data_type IN ('string','number','date','boolean','text')),
    unit              VARCHAR(30),
    is_mandatory_hint BOOLEAN      NOT NULL DEFAULT FALSE,
    display_order     INTEGER      NOT NULL DEFAULT 0,
    group_label       VARCHAR(100),
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (template_id, key)
);

COMMENT ON COLUMN metadata_template_fields.key IS
    'Storage key in devices.metadata JSONB. Immutable after creation to avoid breaking stored values.';

CREATE TABLE device_type_default_templates (
    device_type_id UUID NOT NULL REFERENCES device_types(id) ON DELETE CASCADE,
    template_id    UUID NOT NULL REFERENCES metadata_templates(id) ON DELETE CASCADE,
    PRIMARY KEY (device_type_id, template_id)
);

COMMENT ON TABLE device_type_default_templates IS
    'Which templates are auto-applied when a device of this type is created.';

CREATE TABLE device_applied_templates (
    device_id   UUID NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    template_id UUID NOT NULL REFERENCES metadata_templates(id) ON DELETE CASCADE,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (device_id, template_id)
);

ALTER TABLE devices ADD COLUMN IF NOT EXISTS
    custom_metadata JSONB NOT NULL DEFAULT '{}'::jsonb;

COMMENT ON COLUMN devices.custom_metadata IS
    'Unlimited free-form key-value metadata. Not tied to any template definition.';

CREATE INDEX idx_device_applied_templates_device_id   ON device_applied_templates(device_id);
CREATE INDEX idx_device_applied_templates_template_id ON device_applied_templates(template_id);

-- =============================================================================
-- Seed: __global__ template (auto-applied to every device)
-- =============================================================================

INSERT INTO metadata_templates (id, name, description, is_global, is_system) VALUES
    ('aaaaaaaa-0000-0000-0000-000000000001',
     '__global__',
     'Auto-applied to every device regardless of type',
     TRUE, TRUE);

INSERT INTO metadata_template_fields
    (template_id, key, label, data_type, is_mandatory_hint, display_order, group_label)
VALUES
    ('aaaaaaaa-0000-0000-0000-000000000001', 'manufacturer',      'Manufacturer',      'string', TRUE,  1, 'Identity'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'model',             'Model',             'string', TRUE,  2, 'Identity'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'serial_number',     'Serial Number',     'string', TRUE,  3, 'Identity'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'asset_tag',         'Asset Tag',         'string', FALSE, 4, 'Identity'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'installation_date', 'Installation Date', 'date',   TRUE,  5, 'Acquisition'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'purchase_date',     'Purchase Date',     'date',   FALSE, 6, 'Acquisition'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'supplier',          'Supplier',          'string', FALSE, 7, 'Acquisition'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'warranty_expiry',   'Warranty Expiry',   'date',   TRUE,  8, 'Warranty'),
    ('aaaaaaaa-0000-0000-0000-000000000001', 'warranty_notes',    'Warranty Notes',    'text',   FALSE, 9, 'Warranty');

-- =============================================================================
-- Seed: Motor + VFD Nameplate template
-- =============================================================================

INSERT INTO metadata_templates (id, name, description, is_global, is_system) VALUES
    ('aaaaaaaa-0000-0000-0000-000000000002',
     'Motor + VFD Nameplate',
     'Electrical nameplate data for Motor + VFD devices',
     FALSE, TRUE);

INSERT INTO metadata_template_fields
    (template_id, key, label, data_type, unit, is_mandatory_hint, display_order, group_label)
VALUES
    ('aaaaaaaa-0000-0000-0000-000000000002', 'rated_current_a',    'Rated Current',   'number', 'A',   TRUE,  1, 'Nameplate'),
    ('aaaaaaaa-0000-0000-0000-000000000002', 'rated_voltage_v',    'Rated Voltage',   'number', 'V',   TRUE,  2, 'Nameplate'),
    ('aaaaaaaa-0000-0000-0000-000000000002', 'rated_power_kw',     'Rated Power',     'number', 'kW',  TRUE,  3, 'Nameplate'),
    ('aaaaaaaa-0000-0000-0000-000000000002', 'rated_speed_rpm',    'Rated Speed',     'number', 'RPM', FALSE, 4, 'Nameplate'),
    ('aaaaaaaa-0000-0000-0000-000000000002', 'rated_frequency_hz', 'Rated Frequency', 'number', 'Hz',  FALSE, 5, 'Nameplate');

-- Link Motor + VFD Nameplate → motor_vfd device type
-- motor_vfd id comes from 003_seed_device_types.sql
INSERT INTO device_type_default_templates (device_type_id, template_id) VALUES
    ('11111111-0000-0000-0000-000000000001',
     'aaaaaaaa-0000-0000-0000-000000000002');
```

- [ ] **Step 2: Rebuild the DB container to apply the migration**

```bash
docker compose down -v && docker compose up -d postgres
# Wait ~5s for postgres to init, then verify:
docker compose exec postgres psql -U postgres -d predictive_maintenance \
  -c "\dt metadata_*" \
  -c "SELECT name, is_global, is_system FROM metadata_templates ORDER BY name;"
```

Expected output: 4 new tables listed; 2 template rows (`__global__` and `Motor + VFD Nameplate`).

- [ ] **Step 3: Commit**

```bash
git add database/postgres/005_metadata_templates.sql
git commit -m "feat(db): add metadata_templates schema and seed data"
```

---

## Task 2: ORM Models

**Files:**
- Modify: `services/api/src/models.py`

- [ ] **Step 1: Write failing import test**

Create `services/api/tests/test_metadata_templates.py`:

```python
"""Unit tests for metadata template models and schema helpers."""
import uuid
from datetime import datetime, timezone

import pytest


def test_metadata_template_model_imports():
    from services.api.src.models import (
        MetadataTemplate,
        MetadataTemplateField,
        DeviceTypeDefaultTemplate,
        DeviceAppliedTemplate,
    )
    assert MetadataTemplate.__tablename__ == "metadata_templates"
    assert MetadataTemplateField.__tablename__ == "metadata_template_fields"
    assert DeviceTypeDefaultTemplate.__tablename__ == "device_type_default_templates"
    assert DeviceAppliedTemplate.__tablename__ == "device_applied_templates"


def test_device_model_has_custom_metadata():
    from services.api.src.models import Device
    col_names = {c.name for c in Device.__table__.columns}
    assert "custom_metadata" in col_names
```

- [ ] **Step 2: Run test to verify it fails**

```bash
cd /Users/jirawuth/Projects/predictive-maintenance/services/api
python -m pytest tests/test_metadata_templates.py::test_metadata_template_model_imports -v
```

Expected: `FAILED — ImportError: cannot import name 'MetadataTemplate'`

- [ ] **Step 3: Add the four new ORM models to `services/api/src/models.py`**

Add after the `DeviceHealthSnapshot` class (before `AlertRule`):

```python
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
```

- [ ] **Step 4: Add `custom_metadata` column + `applied_template_rows` relationship to the `Device` model**

In the `Device` class, add after `metadata_`:

```python
    custom_metadata_: Mapped[dict] = mapped_column("custom_metadata", JSONB, nullable=False, default=dict)
```

Add after the `health` relationship:

```python
    applied_template_rows: Mapped[list["DeviceAppliedTemplate"]] = relationship(
        "DeviceAppliedTemplate",
        cascade="all, delete-orphan",
        lazy="select",
    )
```

- [ ] **Step 5: Run tests to verify they pass**

```bash
cd /Users/jirawuth/Projects/predictive-maintenance/services/api
python -m pytest tests/test_metadata_templates.py -v
```

Expected: `2 passed`

- [ ] **Step 6: Commit**

```bash
git add services/api/src/models.py services/api/tests/test_metadata_templates.py
git commit -m "feat(models): add metadata template ORM models and Device.custom_metadata"
```

---

## Task 3: Pydantic Schemas

**Files:**
- Modify: `services/api/src/schemas.py`

- [ ] **Step 1: Write failing schema tests**

Append to `services/api/tests/test_metadata_templates.py`:

```python
def test_metadata_template_field_create_rejects_invalid_type():
    from services.api.src.schemas import MetadataTemplateFieldCreate
    import pytest
    with pytest.raises(Exception):
        MetadataTemplateFieldCreate(key="x", label="X", data_type="blob")


def test_metadata_template_field_create_accepts_valid_types():
    from services.api.src.schemas import MetadataTemplateFieldCreate
    for dt in ("string", "number", "date", "boolean", "text"):
        f = MetadataTemplateFieldCreate(key="x", label="X", data_type=dt)
        assert f.data_type == dt


def test_build_applied_template_with_values():
    from services.api.src.schemas import _build_applied_template_with_values
    fields = [
        type("F", (), {"key": "manufacturer", "label": "Manufacturer", "data_type": "string",
                       "unit": None, "is_mandatory_hint": True, "display_order": 1, "group_label": "Identity"})()
    ]
    template = type("T", (), {
        "id": "aaa", "name": "__global__", "is_global": True, "is_system": True, "fields": fields
    })()
    result = _build_applied_template_with_values(template, {"manufacturer": "ABB"})
    assert result["fields"][0]["value"] == "ABB"
    assert result["fields"][0]["label"] == "Manufacturer"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
python -m pytest tests/test_metadata_templates.py::test_metadata_template_field_create_rejects_invalid_type -v
```

Expected: `FAILED — ImportError: cannot import name 'MetadataTemplateFieldCreate'`

- [ ] **Step 3: Add new schemas to `services/api/src/schemas.py`**

Add after the `# ── Device parameters ─────────` section (after `DeviceParameterResponse`):

```python
# ── Metadata Templates ────────────────────────────────────────────────────────

class MetadataTemplateFieldCreate(BaseModel):
    key:               str  = Field(..., min_length=1, max_length=100)
    label:             str  = Field(..., min_length=1)
    data_type:         str
    unit:              Optional[str]  = None
    is_mandatory_hint: bool = False
    display_order:     int  = 0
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
    # key and data_type are intentionally excluded — immutable after creation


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
    name:        str = Field(..., min_length=1)
    description: Optional[str] = None
    is_global:   bool = False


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
```

- [ ] **Step 4: Update `DeviceCreate` and `DeviceUpdate` to accept `custom_metadata`**

In `DeviceCreate`, add:
```python
    custom_metadata: dict[str, Any] = {}
```

In `DeviceUpdate`, add:
```python
    custom_metadata: Optional[dict[str, Any]] = None
```

- [ ] **Step 5: Update `DeviceDetailResponse` to include `applied_templates` and `custom_metadata`**

Replace the existing `DeviceDetailResponse` class:

```python
class DeviceDetailResponse(DeviceResponse):
    parameters:        list[DeviceParameterSummary]  = []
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
```

- [ ] **Step 6: Run all schema tests**

```bash
python -m pytest tests/test_metadata_templates.py -v
```

Expected: `5 passed`

- [ ] **Step 7: Commit**

```bash
git add services/api/src/schemas.py services/api/tests/test_metadata_templates.py
git commit -m "feat(schemas): add metadata template Pydantic schemas and update DeviceDetailResponse"
```

---

## Task 4: Metadata Templates Router

**Files:**
- Create: `services/api/src/routers/metadata_templates.py`

- [ ] **Step 1: Create the router file**

```python
"""
Metadata Templates — CRUD endpoints.

Manages template definitions and their fields.
Soft-delete with optional async value wipe across all bound devices.
"""

from __future__ import annotations

import asyncio
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from ..database import AsyncSessionLocal, get_db
from ..models import Device, DeviceAppliedTemplate, MetadataTemplate, MetadataTemplateField
from ..schemas import (
    AppliedTemplateWithValues,
    DeleteTemplateBody,
    MetadataTemplateCreate,
    MetadataTemplateFieldCreate,
    MetadataTemplateFieldResponse,
    MetadataTemplateFieldUpdate,
    MetadataTemplateResponse,
    MetadataTemplateUpdate,
    _build_applied_template_with_values,
)

router = APIRouter(prefix="/metadata-templates", tags=["metadata-templates"])


# ── Helpers ───────────────────────────────────────────────────────────────────

def _template_load_options():
    return (selectinload(MetadataTemplate.fields),)


async def _get_template_or_404(template_id: uuid.UUID, db: AsyncSession) -> MetadataTemplate:
    result = await db.execute(
        select(MetadataTemplate)
        .where(MetadataTemplate.id == template_id)
        .options(*_template_load_options())
    )
    template = result.scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=404, detail="Metadata template not found")
    return template


async def _get_field_or_404(
    template_id: uuid.UUID, field_id: uuid.UUID, db: AsyncSession
) -> MetadataTemplateField:
    result = await db.execute(
        select(MetadataTemplateField).where(
            MetadataTemplateField.id == field_id,
            MetadataTemplateField.template_id == template_id,
        )
    )
    field = result.scalar_one_or_none()
    if field is None:
        raise HTTPException(status_code=404, detail="Field not found on this template")
    return field


async def _wipe_template_values(template_id: uuid.UUID, field_keys: list[str]) -> None:
    """Background task: remove field keys from devices.metadata for all bound devices."""
    async with AsyncSessionLocal() as db:
        try:
            dat_result = await db.execute(
                select(DeviceAppliedTemplate.device_id).where(
                    DeviceAppliedTemplate.template_id == template_id
                )
            )
            device_ids = dat_result.scalars().all()

            for device_id in device_ids:
                dev_result = await db.execute(
                    select(Device).where(Device.id == device_id)
                )
                device = dev_result.scalar_one_or_none()
                if device:
                    meta = dict(device.metadata_ or {})
                    for key in field_keys:
                        meta.pop(key, None)
                    device.metadata_ = meta

            await db.commit()
        except Exception:
            await db.rollback()
            raise


# ── Template CRUD ─────────────────────────────────────────────────────────────

@router.get("", response_model=list[MetadataTemplateResponse])
async def list_metadata_templates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(MetadataTemplate)
        .where(MetadataTemplate.deleted_at == None)  # noqa: E711
        .options(*_template_load_options())
        .order_by(MetadataTemplate.created_at)
    )
    return result.scalars().all()


@router.post("", response_model=MetadataTemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_metadata_template(
    body: MetadataTemplateCreate, db: AsyncSession = Depends(get_db)
):
    template = MetadataTemplate(
        name=body.name,
        description=body.description,
        is_global=body.is_global,
        is_system=False,
    )
    db.add(template)
    await db.flush()
    return await _get_template_or_404(template.id, db)


@router.get("/{template_id}", response_model=MetadataTemplateResponse)
async def get_metadata_template(
    template_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    return await _get_template_or_404(template_id, db)


@router.patch("/{template_id}", response_model=MetadataTemplateResponse)
async def update_metadata_template(
    template_id: uuid.UUID,
    body: MetadataTemplateUpdate,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System templates cannot be renamed or have their description changed",
        )
    updates = body.model_dump(exclude_unset=True)
    for field, value in updates.items():
        setattr(template, field, value)
    await db.flush()
    return await _get_template_or_404(template_id, db)


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_metadata_template(
    template_id: uuid.UUID,
    body: DeleteTemplateBody,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.is_system:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="System templates cannot be deleted",
        )
    if template.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Template is already deleted",
        )

    from datetime import datetime, timezone
    template.deleted_at = datetime.now(timezone.utc)
    await db.flush()

    if body.wipe_values:
        field_keys = [f.key for f in template.fields]
        asyncio.create_task(
            _wipe_template_values(template_id, field_keys),
            name=f"wipe-template-{template_id}",
        )


@router.post("/{template_id}/restore", response_model=MetadataTemplateResponse)
async def restore_metadata_template(
    template_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    template = await _get_template_or_404(template_id, db)
    if template.deleted_at is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Template is not deleted",
        )
    template.deleted_at = None
    await db.flush()
    return await _get_template_or_404(template_id, db)


# ── Field CRUD ────────────────────────────────────────────────────────────────

@router.post(
    "/{template_id}/fields",
    response_model=MetadataTemplateFieldResponse,
    status_code=status.HTTP_201_CREATED,
)
async def add_template_field(
    template_id: uuid.UUID,
    body: MetadataTemplateFieldCreate,
    db: AsyncSession = Depends(get_db),
):
    template = await _get_template_or_404(template_id, db)
    if template.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot add fields to a deleted template",
        )
    field = MetadataTemplateField(
        template_id=template_id,
        key=body.key,
        label=body.label,
        data_type=body.data_type,
        unit=body.unit,
        is_mandatory_hint=body.is_mandatory_hint,
        display_order=body.display_order,
        group_label=body.group_label,
    )
    db.add(field)
    await db.flush()
    await db.refresh(field)
    return field


@router.patch(
    "/{template_id}/fields/{field_id}",
    response_model=MetadataTemplateFieldResponse,
)
async def update_template_field(
    template_id: uuid.UUID,
    field_id: uuid.UUID,
    body: MetadataTemplateFieldUpdate,
    db: AsyncSession = Depends(get_db),
):
    field = await _get_field_or_404(template_id, field_id, db)
    updates = body.model_dump(exclude_unset=True)
    for attr, value in updates.items():
        setattr(field, attr, value)
    await db.flush()
    await db.refresh(field)
    return field


@router.delete("/{template_id}/fields/{field_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template_field(
    template_id: uuid.UUID,
    field_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    field = await _get_field_or_404(template_id, field_id, db)
    await db.delete(field)
    await db.flush()
```

- [ ] **Step 2: Verify the router module imports cleanly**

```bash
cd /Users/jirawuth/Projects/predictive-maintenance/services/api
python -c "from src.routers.metadata_templates import router; print('OK', len(router.routes), 'routes')"
```

Expected: `OK 9 routes`

- [ ] **Step 3: Commit**

```bash
git add services/api/src/routers/metadata_templates.py
git commit -m "feat(api): add metadata templates CRUD router"
```

---

## Task 5: Device Applied-Templates Endpoints

**Files:**
- Modify: `services/api/src/routers/devices.py`

- [ ] **Step 1: Add imports at top of `devices.py`**

Add to the existing imports:

```python
from ..models import Device, DeviceAppliedTemplate, DeviceParameter, DeviceTypeDefaultTemplate, MetadataTemplate, ParameterTemplate, PlcConnection
from ..schemas import (
    AppliedTemplateWithValues,
    ApplyTemplateBody,
    ConfigPushResponse,
    DeviceCreate,
    DeviceDetailResponse,
    DeviceResponse,
    DeviceUpdate,
    _build_applied_template_with_values,
)
```

- [ ] **Step 2: Add the `applied_template_rows` eager-load to `_device_load_options`**

Replace the existing `_device_load_options` function:

```python
def _device_load_options():
    """Eager loads required for DeviceResponse / DeviceDetailResponse serializers."""
    return (
        selectinload(Device.plc_connection),
        selectinload(Device.parameters).selectinload(DeviceParameter.template),
        selectinload(Device.applied_template_rows).selectinload(
            DeviceAppliedTemplate.template
        ).selectinload(MetadataTemplate.fields),
    )
```

- [ ] **Step 3: Add the three applied-template endpoints at the bottom of `devices.py`**

```python
# ── Applied Templates ─────────────────────────────────────────────────────────

@router.get("/{device_id}/applied-templates", response_model=list[AppliedTemplateWithValues])
async def list_applied_templates(
    device_id: uuid.UUID, db: AsyncSession = Depends(get_db)
):
    device = await _get_device_or_404(device_id, db)
    meta = dict(device.metadata_ or {})
    return [
        _build_applied_template_with_values(row.template, meta)
        for row in device.applied_template_rows
        if row.template is not None
    ]


@router.post(
    "/{device_id}/applied-templates",
    response_model=AppliedTemplateWithValues,
    status_code=status.HTTP_201_CREATED,
)
async def apply_template_to_device(
    device_id: uuid.UUID,
    body: ApplyTemplateBody,
    db: AsyncSession = Depends(get_db),
):
    device = await _get_device_or_404(device_id, db)

    tmpl_result = await db.execute(
        select(MetadataTemplate)
        .where(MetadataTemplate.id == body.template_id)
        .options(selectinload(MetadataTemplate.fields))
    )
    template = tmpl_result.scalar_one_or_none()
    if template is None:
        raise HTTPException(status_code=404, detail="Metadata template not found")
    if template.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot apply a deleted template",
        )

    already = any(row.template_id == body.template_id for row in device.applied_template_rows)
    if already:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Template is already applied to this device",
        )

    db.add(DeviceAppliedTemplate(device_id=device_id, template_id=body.template_id))
    await db.flush()

    meta = dict(device.metadata_ or {})
    return _build_applied_template_with_values(template, meta)


@router.delete("/{device_id}/applied-templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_template_from_device(
    device_id: uuid.UUID,
    template_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
):
    device = await _get_device_or_404(device_id, db)
    row = next(
        (r for r in device.applied_template_rows if r.template_id == template_id), None
    )
    if row is None:
        raise HTTPException(status_code=404, detail="Template is not applied to this device")
    await db.delete(row)
    await db.flush()
```

- [ ] **Step 4: Verify import**

```bash
python -c "from src.routers.devices import router; print('OK', len(router.routes), 'routes')"
```

Expected: `OK 9 routes` (was 6, now 9 with the 3 new endpoints)

- [ ] **Step 5: Commit**

```bash
git add services/api/src/routers/devices.py
git commit -m "feat(api): add applied-templates endpoints to devices router"
```

---

## Task 6: Auto-Apply Templates on Device Creation

**Files:**
- Modify: `services/api/src/routers/devices.py`

- [ ] **Step 1: Add the `_apply_default_templates` helper to `devices.py`**

Add after `_seed_parameters`:

```python
async def _apply_default_templates(device: Device, db: AsyncSession) -> None:
    """Auto-apply global templates + device-type defaults to a newly created device."""
    global_result = await db.execute(
        select(MetadataTemplate).where(
            MetadataTemplate.is_global == True,  # noqa: E712
            MetadataTemplate.deleted_at == None,  # noqa: E711
        )
    )
    global_templates = global_result.scalars().all()

    type_result = await db.execute(
        select(DeviceTypeDefaultTemplate).where(
            DeviceTypeDefaultTemplate.device_type_id == device.device_type_id
        )
    )
    type_dtts = type_result.scalars().all()

    seen: set[uuid.UUID] = set()
    for tmpl in global_templates:
        if tmpl.id not in seen:
            seen.add(tmpl.id)
            db.add(DeviceAppliedTemplate(device_id=device.id, template_id=tmpl.id))

    for dtt in type_dtts:
        if dtt.template_id not in seen:
            seen.add(dtt.template_id)
            db.add(DeviceAppliedTemplate(device_id=device.id, template_id=dtt.template_id))
```

- [ ] **Step 2: Call `_apply_default_templates` inside `create_device`**

In `create_device`, add after `await _seed_parameters(device, db)`:

```python
    await _apply_default_templates(device, db)
```

- [ ] **Step 3: Handle `custom_metadata` in `create_device`**

In `create_device`, update the `Device(...)` constructor to include:

```python
        custom_metadata_=dict(body.custom_metadata or {}),
```

The full updated constructor:

```python
    device = Device(
        site_id=body.site_id,
        device_type_id=device_type_id,
        plc_connection_id=body.plc_connection_id,
        name=body.name,
        description=body.description,
        location_in_plant=body.location,
        poll_interval_seconds=body.poll_interval_seconds,
        metadata_=_build_metadata(body.metadata, body.rated_current),
        custom_metadata_=dict(body.custom_metadata or {}),
        config_version=1,
    )
```

- [ ] **Step 4: Handle `custom_metadata` in `update_device`**

In `update_device`, add after the `if "metadata" in updates:` block:

```python
    if "custom_metadata" in updates:
        cm = dict(device.custom_metadata_ or {})
        cm.update(updates.pop("custom_metadata") or {})
        device.custom_metadata_ = cm
        changed = True
```

- [ ] **Step 5: Commit**

```bash
git add services/api/src/routers/devices.py
git commit -m "feat(api): auto-apply templates on device creation + custom_metadata support"
```

---

## Task 7: Register Router and Smoke Test

**Files:**
- Modify: `services/api/src/main.py`

- [ ] **Step 1: Register the new router in `main.py`**

Change the import line:

```python
from .routers import device_types, devices, metadata_templates, parameters, plc_connections, readings, sites, ws
```

Add after `app.include_router(device_types.router, prefix=API)`:

```python
app.include_router(metadata_templates.router, prefix=API)
```

- [ ] **Step 2: Start the full stack and verify the new routes exist**

```bash
docker compose up -d
sleep 5
curl -s http://localhost:8000/api/v1/metadata-templates | python3 -m json.tool
```

Expected: JSON array with the 2 seeded templates (`__global__` and `Motor + VFD Nameplate`).

- [ ] **Step 3: Create a new device and verify applied_templates in response**

```bash
# First get a site_id
SITE_ID=$(curl -s http://localhost:8000/api/v1/sites | python3 -c "import sys,json; d=json.load(sys.stdin); print(d[0]['id'])" 2>/dev/null)

# Get motor_vfd device type id
TYPE_ID="11111111-0000-0000-0000-000000000001"

curl -s -X POST http://localhost:8000/api/v1/devices \
  -H "Content-Type: application/json" \
  -d "{\"site_id\": \"$SITE_ID\", \"device_type_id\": \"$TYPE_ID\", \"name\": \"Test Motor Metadata\"}" \
  | python3 -m json.tool | grep -A5 "applied_templates"
```

Expected: Response contains `applied_templates` with 2 entries: `__global__` and `Motor + VFD Nameplate`. Each has the correct `fields` list.

- [ ] **Step 4: Test soft-delete flow**

```bash
# Create a user template
TMPL=$(curl -s -X POST http://localhost:8000/api/v1/metadata-templates \
  -H "Content-Type: application/json" \
  -d '{"name": "Test Template", "description": "Temp"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['id'])")

# Soft-delete it (no wipe)
curl -s -X DELETE http://localhost:8000/api/v1/metadata-templates/$TMPL \
  -H "Content-Type: application/json" \
  -d '{"wipe_values": false}' -o /dev/null -w "%{http_code}"
# Expected: 204

# Verify it no longer appears in active list
curl -s http://localhost:8000/api/v1/metadata-templates | python3 -c \
  "import sys,json; names=[t['name'] for t in json.load(sys.stdin)]; print('Test Template' not in names)"
# Expected: True

# Restore it
curl -s -X POST http://localhost:8000/api/v1/metadata-templates/$TMPL/restore \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['name'])"
# Expected: Test Template
```

- [ ] **Step 5: Commit**

```bash
git add services/api/src/main.py
git commit -m "feat(api): register metadata-templates router"
```

---

## Self-Review

**Spec coverage check:**

| Spec requirement | Task covering it |
|-----------------|-----------------|
| 4 new tables + `custom_metadata` column | Task 1, 2 |
| `is_global` auto-apply on device creation | Task 6 |
| Device-type default templates auto-apply | Task 6 |
| Template CRUD (create, update, soft-delete, restore) | Task 4 |
| Field CRUD (add, edit, delete) | Task 4 |
| `key` and `data_type` immutable on fields | Task 3 (MetadataTemplateFieldUpdate excludes them) |
| System templates cannot be deleted/renamed | Task 4 |
| Soft-delete with optional async value wipe | Task 4 |
| Restore endpoint | Task 4 |
| Applied-templates list/apply/remove on device | Task 5 |
| `applied_templates` merged view in DeviceDetailResponse | Task 3 (schema), Task 2 (eager load) |
| `custom_metadata` in create/update/response | Tasks 3, 6 |
| Backward compat: existing `rated_current_a` still works | Task 2 (custom_metadata_ is separate column), no change to metadata_ logic |
| Seed data: global template + motor nameplate | Task 1 |

**Placeholder scan:** No TBDs. All code blocks are complete.

**Type consistency:** `_build_applied_template_with_values` is defined in `schemas.py` and imported in both `metadata_templates.py` and `devices.py`. `DeviceAppliedTemplate` imported consistently across all files. `custom_metadata_` Python attribute maps to `custom_metadata` DB column in all references.

---

## Execution Handoff

Plan complete and saved to `docs/superpowers/plans/2026-05-17-device-metadata-enhancement.md`.

**Two execution options:**

**1. Subagent-Driven (recommended)** — fresh subagent per task, reviewed between tasks, fast iteration

**2. Inline Execution** — execute tasks in this session with checkpoints

Which approach?

# Device Metadata Enhancement — Design Spec

**Date:** 2026-05-17
**Status:** Approved
**Scope:** Add structured, template-driven mandatory metadata and unlimited free-form optional metadata to devices.

---

## Problem

The current `devices.metadata` JSONB column is a single opaque blob. Its expected keys (`rated_current_a`, `manufacturer`, `model`, etc.) are documented only in a SQL comment — not enforced, not typed, not visible to the frontend as a schema. There is no distinction between "well-known" fields and user-invented custom fields, and no mechanism for admins to extend the metadata schema without a code deploy.

---

## Goals

1. Define named, typed metadata field groups (templates) that can be attached to devices.
2. Support multiple templates per device — templates can be stacked.
3. Auto-apply default templates based on device type at creation time.
4. Support unlimited free-form optional metadata for one-off fields that need no definition.
5. Provide a type management UI surface (CRUD on templates and their fields).
6. Remain backward-compatible — no data migration required for existing devices.

---

## Non-Goals

- Hard API enforcement of mandatory fields (enforcement is UI-only / soft hint).
- Device image management (images require their own `device_images` table and object storage; out of scope here).
- Per-device-type mandatory enforcement at the API layer (v2).

---

## Architecture

```
metadata_templates
  └── metadata_template_fields    (fields within a template)

device_types
  └── device_type_default_templates   (which templates auto-apply on device creation)

devices
  ├── metadata JSONB              (existing; stores values for all template-defined keys)
  ├── custom_metadata JSONB       (NEW; unlimited free-form key-value pairs)
  └── device_applied_templates    (which templates are active on this device instance)
```

**Two JSONB columns on `devices`:**

| Column | Purpose |
|--------|---------|
| `metadata` | Values for keys defined in applied templates. Keys match `metadata_template_fields.key`. |
| `custom_metadata` | User-invented arbitrary key-value pairs. No definition required. No collision with template keys. |

This separation keeps the contract clear: the frontend renders `metadata` using template field definitions (typed, labeled, ordered), and renders `custom_metadata` as a free-form key-value editor.

---

## Database Schema

### New Tables

```sql
CREATE TABLE metadata_templates (
    id          UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(200) NOT NULL UNIQUE,
    description TEXT,
    is_global   BOOLEAN      NOT NULL DEFAULT FALSE,
    -- TRUE = auto-applied to every device regardless of type
    is_system   BOOLEAN      NOT NULL DEFAULT FALSE,
    -- TRUE = cannot be deleted or renamed by users; seeded at deploy time
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    deleted_at  TIMESTAMPTZ  DEFAULT NULL
    -- soft delete: NULL = active; set to NOW() on deletion.
    -- Soft-deleted templates cannot be applied to new devices but their id
    -- remains valid for existing device_applied_templates rows (recoverable).
);

CREATE TABLE metadata_template_fields (
    id                UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    template_id       UUID         NOT NULL REFERENCES metadata_templates(id) ON DELETE CASCADE,
    key               VARCHAR(100) NOT NULL,
    -- storage key used in devices.metadata JSONB (e.g. 'rated_current_a')
    label             VARCHAR(200) NOT NULL,
    -- display name shown in the UI (e.g. 'Rated Current')
    data_type         VARCHAR(20)  NOT NULL
                      CHECK (data_type IN ('string','number','date','boolean','text')),
    unit              VARCHAR(30),
    -- optional unit suffix for number fields (e.g. 'A', 'kW', 'RPM')
    is_mandatory_hint BOOLEAN      NOT NULL DEFAULT FALSE,
    -- UI hint only; the API never rejects a device for missing this field
    display_order     INTEGER      NOT NULL DEFAULT 0,
    group_label       VARCHAR(100),
    -- optional visual section heading within the template form
    created_at        TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    UNIQUE (template_id, key)
);

CREATE TABLE device_type_default_templates (
    device_type_id UUID REFERENCES device_types(id) ON DELETE CASCADE,
    template_id    UUID REFERENCES metadata_templates(id) ON DELETE CASCADE,
    PRIMARY KEY (device_type_id, template_id)
);

CREATE TABLE device_applied_templates (
    device_id   UUID REFERENCES devices(id) ON DELETE CASCADE,
    template_id UUID REFERENCES metadata_templates(id) ON DELETE CASCADE,
    applied_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (device_id, template_id)
);
```

### Modified Table

```sql
ALTER TABLE devices
    ADD COLUMN custom_metadata JSONB NOT NULL DEFAULT '{}'::jsonb;
```

The existing `metadata` column is unchanged.

---

## Seeded Data

### Template: `__global__` (`is_global=TRUE`, `is_system=TRUE`)

Auto-applied to every device at creation time regardless of device type.

| Key | Label | Type | Mandatory hint |
|-----|-------|------|---------------|
| `manufacturer` | Manufacturer | string | Yes |
| `model` | Model | string | Yes |
| `serial_number` | Serial Number | string | Yes |
| `asset_tag` | Asset Tag | string | No |
| `installation_date` | Installation Date | date | Yes |
| `purchase_date` | Purchase Date | date | No |
| `supplier` | Supplier | string | No |
| `warranty_expiry` | Warranty Expiry | date | Yes |
| `warranty_notes` | Warranty Notes | text | No |

### Template: `Motor + VFD Nameplate` (`is_system=TRUE`)

Linked to the `motor_vfd` device type via `device_type_default_templates`. Auto-applied when a motor+VFD device is created.

| Key | Label | Type | Unit | Mandatory hint |
|-----|-------|------|------|---------------|
| `rated_current_a` | Rated Current | number | A | Yes |
| `rated_voltage_v` | Rated Voltage | number | V | Yes |
| `rated_power_kw` | Rated Power | number | kW | Yes |
| `rated_speed_rpm` | Rated Speed | number | RPM | No |
| `rated_frequency_hz` | Rated Frequency | number | Hz | No |

---

## Device Creation Flow

```
Engineer creates device (picks device type)
    │
    ├── API seeds device_applied_templates with:
    │       • all templates where is_global = TRUE
    │       • all templates linked to this device_type via device_type_default_templates
    │
    ├── Wizard renders all applied template fields
    │       • mandatory_hint fields shown with required marker (UI only)
    │       • engineer fills in values
    │
    ├── PATCH /devices/{id} saves values:
    │       • template-defined key values → devices.metadata JSONB
    │       • user-added one-off pairs   → devices.custom_metadata JSONB
    │
    └── Engineer can apply additional templates post-creation:
            POST /devices/{id}/applied-templates  { "template_id": "..." }
```

---

## API

### New Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/metadata-templates` | List all active templates with their fields |
| `POST` | `/metadata-templates` | Create a new template |
| `GET` | `/metadata-templates/{id}` | Get template with all fields |
| `PATCH` | `/metadata-templates/{id}` | Edit template name / description |
| `DELETE` | `/metadata-templates/{id}` | Soft-delete template (see Template Deletion Flow below) |
| `POST` | `/metadata-templates/{id}/restore` | Restore a soft-deleted template |
| `POST` | `/metadata-templates/{id}/fields` | Add a field to a template |
| `PATCH` | `/metadata-templates/{id}/fields/{fid}` | Edit a field (label, type, order, hint) |
| `DELETE` | `/metadata-templates/{id}/fields/{fid}` | Remove a field from a template |
| `GET` | `/devices/{id}/applied-templates` | List templates applied to a device |
| `POST` | `/devices/{id}/applied-templates` | Apply a template to a device |
| `DELETE` | `/devices/{id}/applied-templates/{tid}` | Remove a template from a device |

### Modified `DeviceDetailResponse`

The response adds `applied_templates` (merged definition + value per field) and `custom_metadata`:

```json
{
  "id": "d1e2f3a4-...",
  "name": "Motor 01 — Line A",
  "applied_templates": [
    {
      "id": "...",
      "name": "__global__",
      "fields": [
        { "key": "manufacturer",      "label": "Manufacturer",      "type": "string", "mandatory_hint": true,  "value": "ABB"         },
        { "key": "serial_number",     "label": "Serial Number",     "type": "string", "mandatory_hint": true,  "value": "SN-2024-001" },
        { "key": "installation_date", "label": "Installation Date", "type": "date",   "mandatory_hint": true,  "value": "2024-01-15"  },
        { "key": "warranty_expiry",   "label": "Warranty Expiry",   "type": "date",   "mandatory_hint": true,  "value": "2027-01-15"  },
        { "key": "asset_tag",         "label": "Asset Tag",         "type": "string", "mandatory_hint": false, "value": null          }
      ]
    },
    {
      "id": "...",
      "name": "Motor + VFD Nameplate",
      "fields": [
        { "key": "rated_current_a", "label": "Rated Current", "type": "number", "unit": "A",  "mandatory_hint": true, "value": 45.0  },
        { "key": "rated_voltage_v", "label": "Rated Voltage", "type": "number", "unit": "V",  "mandatory_hint": true, "value": 380.0 },
        { "key": "rated_power_kw",  "label": "Rated Power",   "type": "number", "unit": "kW", "mandatory_hint": true, "value": 15.0  }
      ]
    }
  ],
  "custom_metadata": {
    "coolant_type": "water",
    "line_supervisor": "John Smith"
  }
}
```

### `PATCH /devices/{id}` — updated body

```json
{
  "metadata": {
    "manufacturer": "ABB",
    "rated_current_a": 45.0,
    "warranty_expiry": "2027-01-15"
  },
  "custom_metadata": {
    "coolant_type": "water"
  }
}
```

Both keys are optional and merged (not replaced) into their respective JSONB columns.

### Template Deletion Flow

`DELETE /metadata-templates/{id}` is always a **soft delete** — `deleted_at` is stamped, never a hard `DROP`. The API response includes a `wipe_prompt` flag that the UI uses to present the cleanup choice to the user.

```
User clicks "Delete Template"
    │
    ├── UI asks: "Remove stored values from all devices that have this template applied?"
    │
    ├── User chooses YES
    │       → POST /metadata-templates/{id}/delete  { "wipe_values": true }
    │       → API: sets deleted_at = NOW() on template
    │       → API: queues async background job:
    │               for each device in device_applied_templates for this template:
    │                   remove template's field keys from devices.metadata JSONB
    │                   (does NOT touch custom_metadata)
    │
    └── User chooses NO
            → POST /metadata-templates/{id}/delete  { "wipe_values": false }
            → API: sets deleted_at = NOW() on template
            → Stored values remain in devices.metadata (orphaned but readable)
            → Template no longer appears in GET /metadata-templates (active list)
            → Template cannot be applied to new devices
            → Existing device_applied_templates rows and device data intact

In both cases:
  - The template id remains valid in the database (foreign keys hold)
  - The template is recoverable via POST /metadata-templates/{id}/restore
  - system templates (is_system=TRUE) cannot be soft-deleted
```

---

## Backward Compatibility

- The `metadata` JSONB column is unchanged. Existing keys (`rated_current_a`, `manufacturer`, etc.) stored there continue to work.
- The `_rated_current_from_metadata` helper in `schemas.py` and the `rated_current` field on `DeviceResponse` remain as-is.
- Existing devices with no `device_applied_templates` rows will return `applied_templates: []` and `custom_metadata: {}` until templates are applied (migration can optionally back-fill the global template).

---

## Type Management UI

A settings screen (`/admin/metadata-templates`) allows admins to:

- View all active templates and their fields.
- Create new templates with a name and description.
- Add, reorder, edit, or remove fields within any non-system template.
- Edit fields on system templates (reorder, change label/hint/unit) — but `key` and `data_type` are locked to avoid breaking stored values.
- Assign templates to device types (populates `device_type_default_templates`).
- Soft-delete a template with the prompted wipe choice.
- Restore soft-deleted templates from a "Deleted templates" list.

The global fields (`__global__` template) are editable through this same UI — admins can add, reorder, or update labels on global fields at any time. The `key` values of seeded system fields remain locked.

---

## Resolved Decisions

| # | Decision |
|---|----------|
| OQ-M-01 | Template deletion is always soft (`deleted_at` stamp). On delete, user is prompted to optionally wipe stored values from all bound devices (async job). Either way the template id is preserved and the operation is recoverable via restore. |
| OQ-M-02 | `is_system` template editability by super-admins — deferred to v2. |
| OQ-M-03 | `number` type is sufficient for v1. Currency formatting is a v2 concern. |

## Open Questions

| # | Question | Impact |
|---|----------|--------|
| OQ-M-04 | Should the value-wipe background job be visible in a job status UI, or fire-and-forget with a success toast? | UX |

# ADR-001: Flexible Device Parameter Management and Cloud-to-Edge Config Sync

**Status:** Accepted
**Date:** 2026-05-13
**Deciders:** Engineering Lead, Product Owner

---

## Context

Customers need to create devices with:
1. **Fixed parameters** — always collected for that device type (e.g., motor current, voltage). Standard across all deployments. Used in the core health score model.
2. **Recommended optional parameters** — system-suggested parameters that improve ML prediction quality if available (e.g., DC bus voltage, ambient temperature). Customer enables them if the PLC exposes the data.
3. **User-defined parameters** — any custom PLC tag the customer wants to log (e.g., a process-specific pressure sensor wired to the same PLC). No predefined template; customer names it and maps it.

The edge collector must know what to poll at all times. When the customer changes their parameter configuration in the cloud dashboard, those changes must reach the edge without manual file edits, SSH sessions, or service restarts by IT staff.

Two interlinked problems:
- **Schema problem**: how to model a parameter set that varies per device while keeping the ML pipeline deterministic
- **Sync problem**: how to propagate parameter configuration from cloud to edge reliably

---

## Options Considered

### Option A — Manual YAML on edge (current assumption)
Config file maintained on the edge VM. Changed by SSHing into the device and editing the file.

| Dimension | Assessment |
|-----------|------------|
| Complexity | Low |
| Reliability | Low — human error prone; config can diverge from cloud |
| Scalability | None — does not scale past 2–3 customers |
| Customer experience | Poor — requires IT involvement for every change |

**Pros:** Simple to build first.
**Cons:** Every parameter change requires a support ticket. Config on edge can silently diverge from what the cloud thinks is configured. No audit trail.

---

### Option B — Edge polls cloud REST API for config
Edge calls `GET /api/v1/edge/{edge_id}/config` on a schedule (e.g., every 60 seconds) to check for changes.

| Dimension | Assessment |
|-----------|------------|
| Complexity | Low–Medium |
| Reliability | Medium — edge must handle API unavailability gracefully |
| Scalability | Good |
| Customer experience | Good — changes reflected within 60 seconds |

**Pros:** Simple REST semantics. Edge controls the pull cadence. Easy to implement config versioning (etag / `config_version` field).
**Cons:** Adds HTTP client dependency on edge alongside MQTT. 60-second max lag. Requires cloud API to be reachable even if MQTT is down — but MQTT going down is the exact failure mode we care about.

---

### Option C — MQTT retained messages for config push (Recommended)
Cloud publishes the full device configuration as a retained JSON message to a dedicated MQTT topic. Edge subscribes to this topic on startup and receives the config immediately (retained = always delivered on connect/reconnect). When config changes, cloud publishes a new retained message; edge applies it in real time.

| Dimension | Assessment |
|-----------|------------|
| Complexity | Medium |
| Reliability | High — retained messages survive edge reconnects; edge caches locally |
| Scalability | High — MQTT fan-out is native |
| Customer experience | Excellent — changes applied within seconds, no human intervention |

**Pros:** Single protocol for both data and config. Retained messages solve the reconnect problem elegantly. Edge applies changes live without restart. MQTT QoS 1 guarantees at-least-once delivery.
**Cons:** Config payload size limit (MQTT default 256 KB, EMQX configurable to 1 MB). For large deployments with hundreds of parameters per device, payload must be verified to fit.

---

## Decision

**Option C — MQTT retained messages.**

The edge already has a persistent MQTT connection to the cloud broker. Piggybacking config delivery on the same channel avoids a second protocol, keeps the edge simple, and handles the reconnect/offline scenario better than polling. Retained messages mean the edge always gets its current config as the first message after connecting — even after a factory reboot.

---

## Architecture Design

### Parameter Tier Model

Three tiers, represented as a `tier` field in the `parameter_templates` table:

| Tier | Defined by | Used in ML by default | Customer can disable |
|------|-----------|----------------------|---------------------|
| `fixed` | System (device type template) | Yes — always a core ML feature | No — always collected |
| `recommended` | System (device type template) | Yes — if enabled | Yes — on/off toggle |
| `custom` | Customer | Opt-in — customer chooses | Yes |

**Fixed parameters for a Motor + VFD device type (v1):**
`motor_current`, `motor_voltage`, `motor_temperature`, `motor_speed_rpm`, `motor_power_kw`, `output_frequency_hz`, `fault_code`

**Recommended optional parameters (customer enables if available):**
`ambient_temperature`, `set_point`, `motor_torque`, `dc_bus_voltage`, `heatsink_temperature`, `power_factor`

**Custom parameters:** anything the customer adds — e.g., `line_pressure_psi`, `coolant_flow_rate`.

---

### PostgreSQL Schema

```sql
-- System-defined parameter templates (seeded at deploy time)
CREATE TABLE parameter_templates (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    logical_name    VARCHAR(100) UNIQUE NOT NULL,  -- e.g. 'motor_current'
    display_name    VARCHAR(200) NOT NULL,
    category        VARCHAR(50),   -- 'electrical' | 'thermal' | 'mechanical' | 'process'
    default_unit    VARCHAR(20),
    tier            VARCHAR(20) NOT NULL CHECK (tier IN ('fixed','recommended','custom')),
    default_min     FLOAT,
    default_max     FLOAT,
    is_ml_feature   BOOLEAN DEFAULT TRUE,
    ml_priority     INTEGER,       -- ordering hint for feature vector construction
    description     TEXT,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);

-- Device types (motor_vfd, pump, compressor, fan, conveyor…)
CREATE TABLE device_types (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(100) UNIQUE NOT NULL,
    description TEXT
);

-- Which templates belong to which device type (and whether fixed or recommended)
CREATE TABLE device_type_parameters (
    device_type_id          UUID REFERENCES device_types(id) ON DELETE CASCADE,
    parameter_template_id   UUID REFERENCES parameter_templates(id) ON DELETE CASCADE,
    tier_override           VARCHAR(20),  -- override template tier for this device type
    PRIMARY KEY (device_type_id, parameter_template_id)
);

-- Customer sites
CREATE TABLE sites (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    customer_id UUID NOT NULL,
    name        VARCHAR(200) NOT NULL,
    timezone    VARCHAR(50) DEFAULT 'UTC',
    edge_id     VARCHAR(100) UNIQUE NOT NULL,  -- matches MQTT client ID
    created_at  TIMESTAMPTZ DEFAULT NOW()
);

-- Physical devices registered at a site
CREATE TABLE devices (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id                 UUID REFERENCES sites(id) ON DELETE CASCADE,
    device_type_id          UUID REFERENCES device_types(id),
    name                    VARCHAR(200) NOT NULL,
    description             TEXT,
    plc_host                INET,
    plc_protocol            VARCHAR(20) DEFAULT 'ethernet_ip',  -- 'ethernet_ip' | 'opc_ua' | 'modbus'
    poll_interval_seconds   INTEGER DEFAULT 10,
    is_active               BOOLEAN DEFAULT TRUE,
    config_version          INTEGER DEFAULT 1,  -- incremented on every parameter change
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW()
);

-- Actual parameters configured for each device (the live, customer-edited set)
CREATE TABLE device_parameters (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id               UUID REFERENCES devices(id) ON DELETE CASCADE,
    parameter_template_id   UUID REFERENCES parameter_templates(id),  -- NULL = fully custom
    custom_logical_name     VARCHAR(100),     -- used if template is NULL
    display_name            VARCHAR(200) NOT NULL,
    plc_tag_path            VARCHAR(500) NOT NULL,   -- e.g. 'Motor_01:Drive.Motor_Current'
    unit                    VARCHAR(20),
    scaling_factor          FLOAT DEFAULT 1.0,       -- raw_value * scaling_factor + offset = stored_value
    offset_value            FLOAT DEFAULT 0.0,
    alert_min               FLOAT,
    alert_max               FLOAT,
    is_active               BOOLEAN DEFAULT TRUE,
    is_ml_feature           BOOLEAN DEFAULT TRUE,    -- customer can exclude custom params from ML
    tier                    VARCHAR(20) NOT NULL,    -- copied from template or 'custom'
    created_at              TIMESTAMPTZ DEFAULT NOW(),
    updated_at              TIMESTAMPTZ DEFAULT NOW(),
    CONSTRAINT chk_name CHECK (
        parameter_template_id IS NOT NULL OR custom_logical_name IS NOT NULL
    )
);

-- Config change audit log (who changed what, when)
CREATE TABLE config_change_log (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id       UUID REFERENCES devices(id),
    changed_by      UUID,   -- user_id
    change_type     VARCHAR(50),  -- 'parameter_added' | 'parameter_removed' | 'tag_updated' | etc.
    payload         JSONB,
    config_version  INTEGER,
    created_at      TIMESTAMPTZ DEFAULT NOW()
);
```

---

### MQTT Config Sync Protocol

#### Topic structure

| Topic | Direction | Retained | Purpose |
|-------|-----------|----------|---------|
| `{edge_id}/config` | Cloud → Edge | **Yes** | Full config payload for this edge node |
| `{edge_id}/config/ack` | Edge → Cloud | No | Edge confirms receipt + applied version |
| `{edge_id}/config/request` | Edge → Cloud | No | Edge requests a config refresh (on startup or error) |
| `{edge_id}/data/{device_id}` | Edge → Cloud | No | Time-series data (existing data channel) |
| `{edge_id}/status` | Edge → Cloud | Yes | Edge heartbeat and connection state |

#### Config payload (JSON, published to `{edge_id}/config`)

```json
{
  "config_version": 42,
  "generated_at": "2026-05-13T10:00:00Z",
  "plc": {
    "host": "192.168.1.100",
    "protocol": "ethernet_ip",
    "timeout_ms": 3000
  },
  "devices": [
    {
      "id": "d1e2f3a4-...",
      "name": "Motor 01 — Line A",
      "poll_interval_seconds": 10,
      "is_active": true,
      "parameters": [
        {
          "id": "p1a2b3c4-...",
          "logical_name": "motor_current",
          "display_name": "Motor Current",
          "plc_tag_path": "Motor_01:Drive.Motor_Current",
          "unit": "A",
          "scaling_factor": 1.0,
          "offset_value": 0.0,
          "alert_min": 0.0,
          "alert_max": 45.0,
          "tier": "fixed",
          "is_ml_feature": true
        },
        {
          "id": "p5d6e7f8-...",
          "logical_name": "custom_line_pressure",
          "display_name": "Line Pressure",
          "plc_tag_path": "Process_01:Sensors.Pressure_PSI",
          "unit": "PSI",
          "scaling_factor": 0.1,
          "offset_value": 0.0,
          "alert_min": 20.0,
          "alert_max": 80.0,
          "tier": "custom",
          "is_ml_feature": false
        }
      ]
    }
  ]
}
```

#### Edge config application flow

```
Edge startup
    │
    ├─ Subscribe to {edge_id}/config (retained)
    │       │
    │       ├─ Message received → compare config_version with local cache
    │       │       │
    │       │       ├─ Version unchanged → no action
    │       │       │
    │       │       └─ Version changed → validate payload → write to local cache (SQLite)
    │       │                        → hot-reload polling scheduler
    │       │                        → publish ACK to {edge_id}/config/ack
    │       │
    │       └─ No retained message within 30s → publish to {edge_id}/config/request
    │                                         → wait for cloud to respond
    │
    └─ If MQTT disconnects while polling
            → continue with cached config (SQLite)
            → on reconnect, retained message redelivered automatically
```

#### Local edge config cache (SQLite)

The edge stores the last successfully applied config in its local SQLite database (`edge_cache.db`). This means:
- Edge can operate fully offline with the last known config
- On restart without MQTT connectivity, edge uses cached config rather than failing
- Cache includes `config_version` so edge knows whether an incoming message is new

```sql
CREATE TABLE edge_config_cache (
    id              INTEGER PRIMARY KEY DEFAULT 1,  -- single row
    config_version  INTEGER NOT NULL,
    payload         TEXT NOT NULL,   -- raw JSON
    applied_at      REAL NOT NULL    -- Unix timestamp
);
```

---

### Cloud-Side: Config Generation

When a user saves a device configuration change in the dashboard:

```
User saves device config
        │
        ▼
FastAPI PATCH /devices/{id}/parameters
        │
        ▼
PostgreSQL: update device_parameters, increment devices.config_version
        │
        ▼
Config Builder Service: SELECT all active parameters for all devices at this site
                        → serialize to config JSON payload
        │
        ▼
MQTT Broker: PUBLISH to {edge_id}/config (retained, QoS 1)
        │
        ▼
Config Change Log: INSERT audit record
```

The Config Builder is a small Python function (not a separate service) called within the FastAPI request handler. It assembles the full site config from PostgreSQL and publishes it. If the MQTT broker is unavailable at that moment, the publish is retried with exponential backoff via BullMQ.

---

### ML Feature Vector — Handling Variable Parameter Sets

The Isolation Forest model needs a **fixed-length feature vector** at inference time. With variable parameters per device, naive implementation breaks.

**Approach: Per-device model with a device-specific feature schema**

Each device has its own trained model. The feature schema (ordered list of `parameter_id` → column index) is stored alongside the model in PostgreSQL.

```sql
CREATE TABLE ml_models (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id       UUID REFERENCES devices(id),
    model_type      VARCHAR(50),       -- 'isolation_forest' | 'linear_regression'
    feature_schema  JSONB NOT NULL,    -- {"motor_current": 0, "motor_temp": 1, ...}
    model_artifact  BYTEA,             -- serialized joblib model
    trained_at      TIMESTAMPTZ,
    training_rows   INTEGER,
    contamination   FLOAT,
    status          VARCHAR(20),       -- 'active' | 'training' | 'failed'
    config_version  INTEGER            -- which parameter config this model was trained on
);
```

**Feature schema example:**
```json
{
  "motor_current":        0,
  "motor_voltage":        1,
  "motor_temperature":    2,
  "motor_speed_rpm":      3,
  "motor_power_kw":       4,
  "output_frequency_hz":  5,
  "ambient_temperature":  6
}
```

**When a customer adds or removes a parameter:**
1. `config_version` increments on the device
2. The existing model is marked `stale` (still used for inference until retrained)
3. A BullMQ job is queued: `retrain_model` for this device
4. Retraining uses only the new `is_ml_feature=true` parameters for the new feature schema
5. Once the new model is validated, it replaces the stale one
6. During the retrain window, the stale model continues to serve anomaly scores — with a UI badge "model updating"

**Handling missing values at inference:**
If a `recommended` parameter was added but has only 2 days of data and the model was trained on 30 days, the system fills missing feature values with the parameter's rolling median (not zero). This is stored in `device_parameter_stats` (mean, std, median per parameter per device, updated daily).

---

## InfluxDB Measurement Design

```
measurement: sensor_readings

tags (indexed, low cardinality):
  site_id       = "site-uuid"
  device_id     = "device-uuid"
  parameter_id  = "param-uuid"    ← ties back to device_parameters.id
  unit          = "A"

fields (not indexed):
  value         = 12.34           ← scaled value (after scaling_factor + offset)
  raw_value     = 12.34           ← direct PLC register value before scaling
  anomaly_score = 0.12            ← written by ML service after inference

timestamp: nanosecond precision (UTC)
```

**Why `parameter_id` as a tag and not `logical_name`:**
A device could have the same logical name configured twice (edge case) or a custom parameter with a non-unique name across devices. UUID is the safe key. Dashboard queries join back to PostgreSQL for display names.

**Retention policies:**
- `raw` bucket: 90-day retention, full resolution
- `downsampled_1m` bucket: 2-year retention, 1-minute averages (task: continuous query runs every 5 minutes)
- `downsampled_1h` bucket: 5-year retention, 1-hour averages

---

## Consequences

**What becomes easier:**
- Adding a new parameter to a device takes seconds in the UI; the edge picks it up automatically within the MQTT broker's message delivery latency (~1–5 seconds)
- The ML model self-describes its feature set via `feature_schema` — no hardcoded column mapping anywhere
- Config changes are fully audited in `config_change_log`
- Edge can be rebooted, replaced, or reimaged without losing its config — it will re-receive the retained MQTT config on reconnect

**What becomes harder:**
- The retraining pipeline must be triggered and managed whenever `config_version` changes — adds complexity to the ML service
- Feature schema versioning means the inference service must look up the active model's `feature_schema` for every prediction call (one extra DB read — can be cached in Redis with a short TTL)
- The Config Builder must handle partial failures: if PostgreSQL write succeeds but MQTT publish fails, config is inconsistent. Solved by the BullMQ retry queue and by having the edge request a refresh on startup

**What to revisit:**
- If payload size grows beyond ~200 KB (very large sites), switch to a two-message protocol: `config_meta` (version + hash only) + `config_full` (full payload, fetched on-demand via REST)
- If multiple edges at one site need independent configs (future), topic becomes `{site_id}/{edge_id}/config`

---

## Action Items

- [ ] Seed `parameter_templates` table with all fixed and recommended parameters for `motor_vfd` device type
- [ ] Build `Config Builder` function in FastAPI — assembles and publishes retained config on device save
- [ ] Build edge `ConfigSyncService` — subscribes to config topic, validates, applies, writes cache, publishes ACK
- [ ] Build device parameter CRUD API endpoints (`POST /devices`, `POST /devices/{id}/parameters`, `PATCH`, `DELETE`)
- [ ] Build device configuration UI (device creation wizard: type → fixed params auto-shown → optional params toggle → custom param form → tag paths)
- [ ] Build ML retraining trigger: watch for `config_version` change on a device → queue `retrain_model` BullMQ job
- [ ] Define `device_parameter_stats` table and daily stats update job (for missing-value imputation)

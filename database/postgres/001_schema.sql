-- =============================================================================
-- Predictive Maintenance Platform — PostgreSQL Schema
-- Version: 1.0
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";   -- gen_random_uuid()
CREATE EXTENSION IF NOT EXISTS "pg_trgm";    -- fuzzy text search on device names

-- =============================================================================
-- PARAMETER TEMPLATES
-- System-defined parameter definitions. Seeded at deploy time.
-- Customers cannot modify these; they choose which ones to enable per device.
-- =============================================================================

CREATE TABLE parameter_templates (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    logical_name    VARCHAR(100) UNIQUE NOT NULL,
    display_name    VARCHAR(200) NOT NULL,
    category        VARCHAR(50)  NOT NULL
                    CHECK (category IN ('electrical','thermal','mechanical','process','derived')),
    default_unit    VARCHAR(30),
    tier            VARCHAR(20)  NOT NULL
                    CHECK (tier IN ('fixed','recommended','custom')),
    default_min     FLOAT,
    default_max     FLOAT,
    is_ml_feature   BOOLEAN      NOT NULL DEFAULT TRUE,
    is_derived      BOOLEAN      NOT NULL DEFAULT FALSE,  -- computed, not read from PLC
    ml_priority     INTEGER,     -- lower = higher priority in feature vector
    description     TEXT,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE parameter_templates IS
    'System-defined parameter catalogue. fixed=always collected, recommended=optional but suggested, custom=user-defined.';

-- =============================================================================
-- DEVICE TYPES
-- Motor+VFD, pump, fan, compressor, conveyor, etc.
-- =============================================================================

CREATE TABLE device_types (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(100) UNIQUE NOT NULL,
    description TEXT,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- Which parameter templates belong to which device type
CREATE TABLE device_type_parameters (
    device_type_id          UUID REFERENCES device_types(id)         ON DELETE CASCADE,
    parameter_template_id   UUID REFERENCES parameter_templates(id)  ON DELETE CASCADE,
    tier_override           VARCHAR(20)
                            CHECK (tier_override IN ('fixed','recommended')),
    PRIMARY KEY (device_type_id, parameter_template_id)
);

-- =============================================================================
-- SITES
-- One physical plant / factory location per site.
-- One edge gateway per site (edge_id ties to MQTT client ID).
-- =============================================================================

CREATE TABLE sites (
    id          UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    name        VARCHAR(200) NOT NULL,
    location    VARCHAR(300),
    timezone    VARCHAR(50)  NOT NULL DEFAULT 'Asia/Bangkok',
    edge_id     VARCHAR(100) UNIQUE NOT NULL,
    is_active   BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

-- =============================================================================
-- USERS
-- =============================================================================

CREATE TABLE users (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id         UUID        REFERENCES sites(id) ON DELETE CASCADE,
    email           VARCHAR(255) UNIQUE NOT NULL,
    password_hash   VARCHAR(255) NOT NULL,
    full_name       VARCHAR(200) NOT NULL,
    role            VARCHAR(50)  NOT NULL
                    CHECK (role IN ('operator','engineer','manager','admin')),
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    last_login_at   TIMESTAMPTZ,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_users_site_id ON users(site_id);
CREATE INDEX idx_users_email   ON users(email);

-- =============================================================================
-- PLC CONNECTIONS
-- One row per physical PLC (or communication endpoint) at a site.
-- Multiple devices can share the same PLC connection.
-- =============================================================================

CREATE TABLE plc_connections (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id         UUID         NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    name            VARCHAR(200) NOT NULL,           -- e.g. "Main Panel PLC-01"
    protocol        VARCHAR(20)  NOT NULL
                    CHECK (protocol IN ('modbus_tcp','ethernet_ip','opc_ua')),
    host            INET         NOT NULL,
    port            INTEGER      NOT NULL DEFAULT 502
                    CHECK (port BETWEEN 1 AND 65535),
    unit_id         INTEGER      NOT NULL DEFAULT 1, -- Modbus slave / EIP instance
    timeout_ms      INTEGER      NOT NULL DEFAULT 3000,
    retry_count     INTEGER      NOT NULL DEFAULT 3,
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE plc_connections IS
    'One row per physical PLC endpoint at a site. Many devices share one connection.';

CREATE INDEX idx_plc_connections_site_id ON plc_connections(site_id);

-- =============================================================================
-- DEVICES
-- Physical machines (motors, VFDs) registered at a site.
-- =============================================================================

CREATE TABLE devices (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id                 UUID        NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    device_type_id          UUID        REFERENCES device_types(id),
    plc_connection_id       UUID        REFERENCES plc_connections(id) ON DELETE SET NULL,
    name                    VARCHAR(200) NOT NULL,
    description             TEXT,
    location_in_plant       VARCHAR(200),

    -- Polling
    poll_interval_seconds   INTEGER      NOT NULL DEFAULT 10
                            CHECK (poll_interval_seconds BETWEEN 1 AND 3600),

    -- Nameplate data (used for derived calculations: motor load %, etc.)
    metadata                JSONB        NOT NULL DEFAULT '{}'::jsonb,
    -- metadata keys: rated_current_a, rated_speed_rpm, rated_power_kw,
    --                rated_voltage_v, rated_frequency_hz, manufacturer, model

    -- Config versioning (incremented on every parameter change, drives MQTT config push)
    config_version          INTEGER      NOT NULL DEFAULT 1,

    is_active               BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_devices_site_id ON devices(site_id);

-- =============================================================================
-- DEVICE PARAMETERS
-- The live, customer-configured parameter set for each device.
-- Rows here drive what the edge collector polls and what the ML uses.
-- =============================================================================

CREATE TABLE device_parameters (
    id                      UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id               UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,

    -- Link to system template (NULL = fully custom parameter)
    parameter_template_id   UUID        REFERENCES parameter_templates(id),
    custom_logical_name     VARCHAR(100),   -- required when template is NULL

    display_name            VARCHAR(200) NOT NULL,
    plc_tag_path            VARCHAR(500),   -- NULL for derived parameters (computed, not polled)
    unit                    VARCHAR(30),

    -- Scaling: stored_value = raw_value * scaling_factor + offset_value
    scaling_factor          FLOAT        NOT NULL DEFAULT 1.0,
    offset_value            FLOAT        NOT NULL DEFAULT 0.0,

    -- Alert limits (NULL = no limit alert for this parameter)
    alert_min               FLOAT,
    alert_max               FLOAT,

    tier                    VARCHAR(20)  NOT NULL
                            CHECK (tier IN ('fixed','recommended','custom')),
    is_active               BOOLEAN      NOT NULL DEFAULT TRUE,
    is_ml_feature           BOOLEAN      NOT NULL DEFAULT TRUE,
    is_derived              BOOLEAN      NOT NULL DEFAULT FALSE,

    -- Static (nameplate) vs time-series (PLC-polled)
    is_static               BOOLEAN      NOT NULL DEFAULT FALSE,
    static_value            FLOAT,
    log_to_influx           BOOLEAN      NOT NULL DEFAULT TRUE,

    created_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ  NOT NULL DEFAULT NOW(),

    CONSTRAINT chk_name_required CHECK (
        parameter_template_id IS NOT NULL OR custom_logical_name IS NOT NULL
    ),
    CONSTRAINT chk_derived_no_tag CHECK (
        NOT is_derived OR plc_tag_path IS NULL
    ),
    CONSTRAINT chk_static_no_tag CHECK (
        NOT is_static OR plc_tag_path IS NULL
    ),
    CONSTRAINT chk_static_has_value CHECK (
        NOT is_static OR static_value IS NOT NULL
    )
);

CREATE INDEX idx_device_params_device_id   ON device_parameters(device_id);
CREATE INDEX idx_device_params_template_id ON device_parameters(parameter_template_id);

-- Rolling statistics per parameter — used by ML for missing-value imputation
CREATE TABLE device_parameter_stats (
    parameter_id    UUID        PRIMARY KEY REFERENCES device_parameters(id) ON DELETE CASCADE,
    mean            FLOAT,
    std_dev         FLOAT,
    median          FLOAT,
    p05             FLOAT,      -- 5th percentile (lower baseline)
    p95             FLOAT,      -- 95th percentile (upper baseline)
    sample_count    INTEGER     DEFAULT 0,
    computed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =============================================================================
-- DEVICE HEALTH SNAPSHOT
-- Denormalised current health state per device.
-- Written by the ML service after each scoring cycle.
-- Used for fast dashboard overview queries (no InfluxDB call needed).
-- =============================================================================

CREATE TABLE device_health_snapshots (
    device_id           UUID        PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
    health_score        FLOAT       CHECK (health_score BETWEEN 0 AND 100),
    anomaly_score       FLOAT,      -- raw Isolation Forest decision function output
    status              VARCHAR(20) NOT NULL DEFAULT 'unknown'
                        CHECK (status IN ('healthy','warning','critical','offline','unknown')),
    active_alert_count  INTEGER     NOT NULL DEFAULT 0,
    last_data_at        TIMESTAMPTZ,
    last_scored_at      TIMESTAMPTZ,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- =============================================================================
-- ALERT RULES
-- Configurable conditions that trigger alerts. Auto-seeded with defaults
-- when a device is created; customer can adjust thresholds.
-- =============================================================================

CREATE TABLE alert_rules (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id       UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    name            VARCHAR(200) NOT NULL,
    rule_type       VARCHAR(50)  NOT NULL
                    CHECK (rule_type IN (
                        'threshold_high',
                        'threshold_low',
                        'anomaly_score',
                        'health_score',
                        'no_data',
                        'trend_rising',
                        'trend_falling'
                    )),
    -- For threshold / trend rules:
    parameter_id    UUID        REFERENCES device_parameters(id) ON DELETE CASCADE,
    threshold_value FLOAT,
    -- For health_score / anomaly_score rules, threshold_value = the score cutoff

    severity        VARCHAR(20)  NOT NULL DEFAULT 'warning'
                    CHECK (severity IN ('warning','critical')),

    -- Suppression
    cooldown_minutes INTEGER     NOT NULL DEFAULT 30,

    -- Notification channels (per-rule override)
    notify_email    BOOLEAN      NOT NULL DEFAULT TRUE,
    notify_teams    BOOLEAN      NOT NULL DEFAULT TRUE,
    notify_line     BOOLEAN      NOT NULL DEFAULT TRUE,

    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_alert_rules_device_id ON alert_rules(device_id);

-- =============================================================================
-- ALERTS
-- Generated alert events. One row per trigger.
-- =============================================================================

CREATE TABLE alerts (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id           UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    alert_rule_id       UUID        REFERENCES alert_rules(id) ON DELETE SET NULL,
    rule_type           VARCHAR(50) NOT NULL,
    parameter_id        UUID        REFERENCES device_parameters(id) ON DELETE SET NULL,
    severity            VARCHAR(20) NOT NULL,
    trigger_value       FLOAT,
    threshold_value     FLOAT,
    message             TEXT        NOT NULL,
    status              VARCHAR(20) NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active','acknowledged','resolved','suppressed')),

    -- Timestamps
    triggered_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at     TIMESTAMPTZ,
    acknowledged_by     UUID        REFERENCES users(id) ON DELETE SET NULL,
    resolved_at         TIMESTAMPTZ,
    note                TEXT        -- operator note on acknowledgement/resolution
);

CREATE INDEX idx_alerts_device_id    ON alerts(device_id);
CREATE INDEX idx_alerts_status       ON alerts(status);
CREATE INDEX idx_alerts_triggered_at ON alerts(triggered_at DESC);

-- =============================================================================
-- ALERT NOTIFICATIONS
-- Delivery log: one row per channel per alert attempt.
-- =============================================================================

CREATE TABLE alert_notifications (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    alert_id        UUID        NOT NULL REFERENCES alerts(id) ON DELETE CASCADE,
    channel         VARCHAR(20) NOT NULL
                    CHECK (channel IN ('email','teams','line')),
    status          VARCHAR(20) NOT NULL DEFAULT 'pending'
                    CHECK (status IN ('pending','sent','failed')),
    recipient       VARCHAR(300),
    sent_at         TIMESTAMPTZ,
    error_message   TEXT,
    attempt_count   INTEGER     NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_alert_notifications_alert_id ON alert_notifications(alert_id);

-- =============================================================================
-- MAINTENANCE LOGS
-- Records of maintenance events. Engineers log these after any intervention.
-- A logged maintenance event can trigger an ML baseline reset.
-- =============================================================================

CREATE TABLE maintenance_logs (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id           UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    performed_by        UUID        REFERENCES users(id) ON DELETE SET NULL,
    related_alert_id    UUID        REFERENCES alerts(id) ON DELETE SET NULL,
    maintenance_type    VARCHAR(50) NOT NULL
                        CHECK (maintenance_type IN (
                            'corrective',   -- fix after failure
                            'preventive',   -- scheduled interval
                            'predictive',   -- triggered by this system
                            'inspection'    -- visual/manual check only
                        )),
    title               VARCHAR(200) NOT NULL,
    description         TEXT,
    parts_replaced      TEXT,
    downtime_minutes    INTEGER,
    performed_at        TIMESTAMPTZ  NOT NULL,
    reset_baseline      BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at          TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_maintenance_logs_device_id    ON maintenance_logs(device_id);
CREATE INDEX idx_maintenance_logs_performed_at ON maintenance_logs(performed_at DESC);

-- =============================================================================
-- ML MODELS
-- One model record per device per model type.
-- The ML service manages training, versioning, and promotion.
-- =============================================================================

CREATE TABLE ml_models (
    id                  UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id           UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    model_type          VARCHAR(50) NOT NULL
                        CHECK (model_type IN ('isolation_forest','linear_regression')),

    -- Feature schema: maps logical_name → column index in the feature vector
    -- e.g. {"motor_current": 0, "motor_temperature": 1, ...}
    feature_schema      JSONB       NOT NULL,

    -- Serialised model artifact (joblib pickle). Stored in DB for v1 simplicity.
    -- Move to object storage (S3-compatible / MinIO) in v2.
    model_artifact      BYTEA,

    -- Training metadata
    training_start      TIMESTAMPTZ,
    training_end        TIMESTAMPTZ,
    trained_at          TIMESTAMPTZ,
    training_rows       INTEGER,
    contamination       FLOAT,      -- Isolation Forest contamination param used

    -- Links model to the device config version it was trained on
    config_version      INTEGER,

    status              VARCHAR(20) NOT NULL DEFAULT 'training'
                        CHECK (status IN ('training','active','stale','failed')),

    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_ml_models_device_id ON ml_models(device_id);
CREATE INDEX idx_ml_models_status    ON ml_models(status);

-- =============================================================================
-- CONFIG CHANGE LOG
-- Audit trail for every device configuration change.
-- =============================================================================

CREATE TABLE config_change_log (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    device_id       UUID        NOT NULL REFERENCES devices(id) ON DELETE CASCADE,
    changed_by      UUID        REFERENCES users(id) ON DELETE SET NULL,
    change_type     VARCHAR(80) NOT NULL,
    -- e.g. 'parameter_added' | 'parameter_removed' | 'tag_path_updated'
    --      'threshold_updated' | 'poll_interval_updated' | 'device_created'
    payload         JSONB,      -- before/after values
    config_version  INTEGER     NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_config_change_log_device_id ON config_change_log(device_id);

-- =============================================================================
-- EDGE STATUS
-- Last-known state of each edge gateway.
-- Updated by the ingestion service when it processes messages from the edge.
-- =============================================================================

CREATE TABLE edge_status (
    edge_id             VARCHAR(100) PRIMARY KEY,
    site_id             UUID         REFERENCES sites(id) ON DELETE CASCADE,
    last_seen_at        TIMESTAMPTZ,
    applied_config_version INTEGER,
    mqtt_client_id      VARCHAR(200),
    ip_address          INET,
    software_version    VARCHAR(50),
    status              VARCHAR(20) DEFAULT 'unknown'
                        CHECK (status IN ('online','offline','unknown'))
);

-- =============================================================================
-- HELPER: auto-update updated_at on devices and device_parameters
-- =============================================================================

CREATE OR REPLACE FUNCTION update_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_devices_updated_at
    BEFORE UPDATE ON devices
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

CREATE TRIGGER trg_device_params_updated_at
    BEFORE UPDATE ON device_parameters
    FOR EACH ROW EXECUTE FUNCTION update_updated_at();

-- =============================================================================
-- HELPER: auto-insert health snapshot row when a new device is created
-- =============================================================================

CREATE OR REPLACE FUNCTION init_device_health_snapshot()
RETURNS TRIGGER AS $$
BEGIN
    INSERT INTO device_health_snapshots (device_id, status)
    VALUES (NEW.id, 'unknown')
    ON CONFLICT (device_id) DO NOTHING;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER trg_init_health_snapshot
    AFTER INSERT ON devices
    FOR EACH ROW EXECUTE FUNCTION init_device_health_snapshot();

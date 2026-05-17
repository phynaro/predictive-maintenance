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
INSERT INTO device_type_default_templates (device_type_id, template_id) VALUES
    ('11111111-0000-0000-0000-000000000001',
     'aaaaaaaa-0000-0000-0000-000000000002');

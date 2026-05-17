-- =============================================================================
-- Seed: Device Types and their default parameter assignments
-- =============================================================================

-- ── Device Types ──────────────────────────────────────────────────────────────

INSERT INTO device_types (id, name, description) VALUES
    ('11111111-0000-0000-0000-000000000001',
     'motor_vfd',
     'AC induction motor controlled by a Variable Frequency Drive (VFD). Primary device type for this platform. Supports PowerFlex, Danfoss, ABB, Siemens, Delta drives reading via PLC Ethernet/IP.'),

    ('11111111-0000-0000-0000-000000000002',
     'motor_direct',
     'AC motor running at fixed frequency (DOL or star-delta start, no VFD). Fewer parameters available — no frequency, DC bus, or torque readings.'),

    ('11111111-0000-0000-0000-000000000003',
     'pump',
     'Centrifugal or positive-displacement pump. May include flow rate and pressure sensors as custom parameters.'),

    ('11111111-0000-0000-0000-000000000004',
     'fan_blower',
     'Industrial fan or blower driven by motor+VFD. Similar parameter set to motor_vfd; airflow can be added as a custom parameter.'),

    ('11111111-0000-0000-0000-000000000005',
     'conveyor',
     'Belt or chain conveyor. Speed and current are primary signals; tension or load cell readings can be added as custom parameters.'),

    ('11111111-0000-0000-0000-000000000099',
     'custom',
     'Blank device — add your own parameters manually.');

-- ── Motor + VFD parameter assignments ────────────────────────────────────────
-- Assigns which parameter templates are active for the motor_vfd device type.
-- tier_override = NULL means use the template's own tier.

INSERT INTO device_type_parameters (device_type_id, parameter_template_id, tier_override)
SELECT
    '11111111-0000-0000-0000-000000000001',
    id,
    NULL
FROM parameter_templates
WHERE logical_name IN (
    -- Fixed (always collected)
    'motor_current',
    'motor_voltage',
    'motor_temperature',
    'motor_speed_rpm',
    'motor_power_kw',
    'output_frequency_hz',
    'fault_code',
    -- Recommended optional
    'motor_torque',
    'ambient_temperature',
    'set_point',
    'dc_bus_voltage',
    'heatsink_temperature',
    'output_current',
    'input_power_factor',
    -- Derived (computed, no PLC tag required)
    'motor_load_pct',
    'delta_temperature',
    'set_point_deviation'
);

-- ── Motor Direct (no VFD) parameter assignments ───────────────────────────────
-- Fewer parameters: no VFD-specific readings.

INSERT INTO device_type_parameters (device_type_id, parameter_template_id, tier_override)
SELECT
    '11111111-0000-0000-0000-000000000002',
    id,
    CASE
        WHEN logical_name IN ('motor_current','motor_voltage','motor_temperature','fault_code')
        THEN 'fixed'
        ELSE 'recommended'
    END
FROM parameter_templates
WHERE logical_name IN (
    'motor_current',
    'motor_voltage',
    'motor_temperature',
    'motor_power_kw',
    'ambient_temperature',
    'fault_code',
    'motor_load_pct',
    'delta_temperature'
);

-- ── Pump parameter assignments ────────────────────────────────────────────────

INSERT INTO device_type_parameters (device_type_id, parameter_template_id, tier_override)
SELECT
    '11111111-0000-0000-0000-000000000003',
    id,
    NULL
FROM parameter_templates
WHERE logical_name IN (
    'motor_current',
    'motor_voltage',
    'motor_temperature',
    'motor_speed_rpm',
    'motor_power_kw',
    'output_frequency_hz',
    'fault_code',
    'ambient_temperature',
    'set_point',
    'motor_load_pct',
    'delta_temperature',
    'set_point_deviation'
);

-- ── Fan / Blower and Conveyor: same as motor_vfd minus VFD-specific params ────

INSERT INTO device_type_parameters (device_type_id, parameter_template_id, tier_override)
SELECT
    '11111111-0000-0000-0000-000000000004',
    id,
    NULL
FROM parameter_templates
WHERE logical_name IN (
    'motor_current','motor_voltage','motor_temperature','motor_speed_rpm',
    'motor_power_kw','output_frequency_hz','fault_code',
    'ambient_temperature','set_point','motor_load_pct','delta_temperature','set_point_deviation'
);

INSERT INTO device_type_parameters (device_type_id, parameter_template_id, tier_override)
SELECT
    '11111111-0000-0000-0000-000000000005',
    id,
    NULL
FROM parameter_templates
WHERE logical_name IN (
    'motor_current','motor_voltage','motor_temperature','motor_speed_rpm',
    'motor_power_kw','output_frequency_hz','fault_code',
    'ambient_temperature','set_point','motor_load_pct','delta_temperature','set_point_deviation'
);

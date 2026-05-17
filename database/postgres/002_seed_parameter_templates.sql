-- =============================================================================
-- Seed: Parameter Templates
-- These are the system-defined parameter definitions.
-- Customers cannot edit these rows; they configure per-device mappings
-- in the device_parameters table.
-- =============================================================================

INSERT INTO parameter_templates
    (logical_name, display_name, category, default_unit, tier,
     default_min, default_max, is_ml_feature, is_derived, ml_priority, description)
VALUES

-- ── FIXED — always collected for Motor + VFD ─────────────────────────────────

('motor_current',
 'Motor Current',
 'electrical', 'A', 'fixed',
 0, 500, TRUE, FALSE, 1,
 'RMS phase current drawn by the motor. Primary indicator of load and winding health.'),

('motor_voltage',
 'Motor Voltage',
 'electrical', 'V', 'fixed',
 0, 700, TRUE, FALSE, 2,
 'Supply voltage at motor terminals. Used for voltage imbalance and power quality detection.'),

('motor_temperature',
 'Motor Temperature',
 'thermal', '°C', 'fixed',
 0, 200, TRUE, FALSE, 3,
 'Winding or bearing temperature reported by the drive or embedded sensor. Key thermal health indicator.'),

('motor_speed_rpm',
 'Motor Speed',
 'mechanical', 'RPM', 'fixed',
 0, 6000, TRUE, FALSE, 4,
 'Actual rotor speed. Deviations from set point indicate control loop or mechanical issues.'),

('motor_power_kw',
 'Motor Power',
 'electrical', 'kW', 'fixed',
 0, 1000, TRUE, FALSE, 5,
 'Active power consumption. Trending upward at constant load signals mechanical degradation.'),

('output_frequency_hz',
 'Output Frequency',
 'electrical', 'Hz', 'fixed',
 0, 120, TRUE, FALSE, 6,
 'VFD output frequency. Slip between commanded and actual frequency indicates VFD or motor issues.'),

('fault_code',
 'Fault Code',
 'process', NULL, 'fixed',
 NULL, NULL, FALSE, FALSE, NULL,
 'Active fault code from VFD or PLC. Stored as raw integer; decoded by the display layer using brand-specific lookup.'),

-- ── RECOMMENDED — optional, improve ML prediction quality ────────────────────

('motor_torque',
 'Motor Torque',
 'mechanical', 'Nm', 'recommended',
 0, 5000, TRUE, FALSE, 7,
 'Output torque estimate from the drive. High torque at low speed can indicate mechanical binding.'),

('ambient_temperature',
 'Ambient Temperature',
 'thermal', '°C', 'recommended',
 -20, 60, TRUE, FALSE, 8,
 'Room or enclosure ambient temperature. Used to compute Delta T (motor temp − ambient) which normalises for seasonal variation.'),

('set_point',
 'Speed Set Point',
 'process', 'RPM', 'recommended',
 0, 6000, TRUE, FALSE, 9,
 'Commanded speed set point from the control system. Used with motor_speed_rpm to compute set point deviation.'),

('dc_bus_voltage',
 'DC Bus Voltage',
 'electrical', 'V', 'recommended',
 0, 800, TRUE, FALSE, 10,
 'Internal DC bus voltage of the VFD. Gradual decline indicates capacitor degradation. One of the earliest VFD aging signals.'),

('heatsink_temperature',
 'Heat Sink Temperature',
 'thermal', '°C', 'recommended',
 0, 150, TRUE, FALSE, 11,
 'VFD heat sink temperature. Separate from motor temperature. Rising trend signals cooling fan or IGBT issues.'),

('output_current',
 'VFD Output Current',
 'electrical', 'A', 'recommended',
 0, 500, TRUE, FALSE, 12,
 'Current at VFD output terminals (post-drive). Compare with motor_current to detect cabling or connector issues.'),

('input_power_factor',
 'Input Power Factor',
 'electrical', NULL, 'recommended',
 0, 1, TRUE, FALSE, 13,
 'Power factor at the drive input. Degradation may indicate harmonic issues or upstream power quality problems.'),

-- ── DERIVED — computed from other parameters, not polled from PLC ─────────────

('motor_load_pct',
 'Motor Load %',
 'mechanical', '%', 'recommended',
 0, 150, TRUE, TRUE, 14,
 'Derived: (motor_current / rated_current) × 100. Requires rated_current in device metadata. Values > 100% indicate overload.'),

('delta_temperature',
 'Delta Temperature (Motor − Ambient)',
 'thermal', '°C', 'recommended',
 0, 150, TRUE, TRUE, 15,
 'Derived: motor_temperature − ambient_temperature. Removes seasonal ambient variation for cleaner thermal trending.'),

('set_point_deviation',
 'Set Point Deviation',
 'process', '%', 'recommended',
 0, 100, TRUE, TRUE, 16,
 'Derived: |motor_speed_rpm − set_point| / set_point × 100. Quantifies how far actual speed deviates from commanded. VFD control loop health indicator.');

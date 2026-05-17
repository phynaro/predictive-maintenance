-- Migration: static parameters and per-parameter Influx logging
-- Run manually on existing databases: psql $POSTGRES_URL -f 004_device_parameter_kinds.sql

ALTER TABLE device_parameters
  ADD COLUMN IF NOT EXISTS is_static      BOOLEAN NOT NULL DEFAULT FALSE,
  ADD COLUMN IF NOT EXISTS static_value   DOUBLE PRECISION,
  ADD COLUMN IF NOT EXISTS log_to_influx  BOOLEAN NOT NULL DEFAULT TRUE;

DO $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'chk_static_no_tag'
  ) THEN
    ALTER TABLE device_parameters ADD CONSTRAINT chk_static_no_tag
      CHECK (NOT is_static OR plc_tag_path IS NULL);
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint WHERE conname = 'chk_static_has_value'
  ) THEN
    ALTER TABLE device_parameters ADD CONSTRAINT chk_static_has_value
      CHECK (NOT is_static OR static_value IS NOT NULL);
  END IF;
END $$;

INSERT INTO device_types (id, name, description) VALUES
    ('11111111-0000-0000-0000-000000000099',
     'custom',
     'Blank device — add your own parameters manually.')
ON CONFLICT (name) DO NOTHING;

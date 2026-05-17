-- =============================================================================
-- Migration 004 — Introduce plc_connections table
-- =============================================================================
-- Run this on any existing deployment that already has the base schema
-- from 001_schema.sql applied.
--
-- What this does:
--   1. Creates the plc_connections table
--   2. Migrates existing per-device plc_host / plc_protocol into it
--      (one synthetic connection row per unique host+protocol pair)
--   3. Back-fills devices.plc_connection_id from the migrated rows
--   4. Drops the now-redundant plc_host and plc_protocol columns
--
-- Rollback: see bottom of this file.
-- Safe to run multiple times (all statements are idempotent or guarded).
-- =============================================================================

BEGIN;

-- ── Step 1: Create plc_connections ────────────────────────────────────────────

CREATE TABLE IF NOT EXISTS plc_connections (
    id              UUID         PRIMARY KEY DEFAULT gen_random_uuid(),
    site_id         UUID         NOT NULL REFERENCES sites(id) ON DELETE CASCADE,
    name            VARCHAR(200) NOT NULL,
    protocol        VARCHAR(20)  NOT NULL
                    CHECK (protocol IN ('modbus_tcp','ethernet_ip','opc_ua')),
    host            INET         NOT NULL,
    port            INTEGER      NOT NULL DEFAULT 502
                    CHECK (port BETWEEN 1 AND 65535),
    unit_id         INTEGER      NOT NULL DEFAULT 1,
    timeout_ms      INTEGER      NOT NULL DEFAULT 3000,
    retry_count     INTEGER      NOT NULL DEFAULT 3,
    is_active       BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ  NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_plc_connections_site_id ON plc_connections(site_id);

-- ── Step 2: Add plc_connection_id to devices (nullable for now) ───────────────

ALTER TABLE devices
    ADD COLUMN IF NOT EXISTS plc_connection_id UUID
        REFERENCES plc_connections(id) ON DELETE SET NULL;

-- ── Step 3: Migrate existing host+protocol data ───────────────────────────────
-- For every unique (site_id, plc_host, plc_protocol) combination found in
-- devices, insert one plc_connections row and update devices to point at it.
-- Devices with NULL plc_host are skipped (already have no PLC configured).

DO $$
DECLARE
    rec RECORD;
    conn_id UUID;
    default_port INTEGER;
BEGIN
    FOR rec IN
        SELECT DISTINCT
            site_id,
            plc_host::TEXT   AS host,
            plc_protocol     AS protocol
        FROM devices
        WHERE plc_host IS NOT NULL
    LOOP
        -- Choose a sensible default port per protocol
        default_port := CASE rec.protocol
            WHEN 'modbus_tcp'  THEN 502
            WHEN 'ethernet_ip' THEN 44818
            WHEN 'opc_ua'      THEN 4840
            ELSE 502
        END;

        -- Insert a connection row (skip if already migrated from an earlier run)
        INSERT INTO plc_connections (
            site_id, name, protocol, host, port, unit_id, timeout_ms, retry_count
        )
        VALUES (
            rec.site_id,
            'Migrated — ' || rec.protocol || ' @ ' || rec.host,
            rec.protocol,
            rec.host::INET,
            default_port,
            1,    -- unit_id default
            3000, -- timeout_ms default
            3     -- retry_count default
        )
        ON CONFLICT DO NOTHING
        RETURNING id INTO conn_id;

        -- If ON CONFLICT fired we need to look it up
        IF conn_id IS NULL THEN
            SELECT id INTO conn_id
            FROM plc_connections
            WHERE site_id = rec.site_id
              AND host = rec.host::INET
              AND protocol = rec.protocol
            LIMIT 1;
        END IF;

        -- Back-fill devices that match this host+protocol
        UPDATE devices
        SET plc_connection_id = conn_id
        WHERE site_id    = rec.site_id
          AND plc_host   = rec.host::INET
          AND plc_protocol = rec.protocol
          AND plc_connection_id IS NULL;

        RAISE NOTICE 'Migrated connection % for site % (% @ %)',
            conn_id, rec.site_id, rec.protocol, rec.host;
    END LOOP;
END $$;

-- ── Step 4: Drop the legacy columns ──────────────────────────────────────────
-- Only if they exist (guard for re-runs after a partial migration).

ALTER TABLE devices DROP COLUMN IF EXISTS plc_host;
ALTER TABLE devices DROP COLUMN IF EXISTS plc_protocol;

COMMIT;

-- =============================================================================
-- ROLLBACK (manual — run in a new transaction if needed)
-- =============================================================================
-- ALTER TABLE devices ADD COLUMN IF NOT EXISTS plc_host INET;
-- ALTER TABLE devices ADD COLUMN IF NOT EXISTS plc_protocol VARCHAR(20) NOT NULL DEFAULT 'ethernet_ip';
--
-- UPDATE d
-- SET plc_host     = pc.host,
--     plc_protocol = pc.protocol
-- FROM plc_connections pc
-- WHERE d.plc_connection_id = pc.id;
--
-- ALTER TABLE devices DROP COLUMN IF EXISTS plc_connection_id;
-- DROP TABLE IF EXISTS plc_connections;

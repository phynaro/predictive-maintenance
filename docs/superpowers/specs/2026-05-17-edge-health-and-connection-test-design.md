# Design: Edge Health Status + PLC Connection Test

**Date:** 2026-05-17
**Status:** Approved — pending implementation plan
**Scope:** Two sequential features that share the same MQTT infrastructure

---

## Problem

When an operator adds a new device in the setup wizard (Step 3 — PLC Connection), they have no way to know:

1. Whether the edge gateway is reachable at all (it might be offline, rebooting, or misconfigured)
2. Whether the PLC at the entered IP/port is reachable from the plant network

Without these checks, the operator creates a device, pushes config, and only discovers the problem hours later when no data appears in the dashboard.

---

## Feature 1 — Edge Health Status

### Goal

Expose whether the edge for a site is online, offline, or stale, so the wizard and dashboard can gate PLC-dependent operations on edge availability.

### What already exists

| Component | State |
|-----------|-------|
| `edge_status` table (PostgreSQL) | Exists — schema has `edge_id, site_id, last_seen_at, applied_config_version, status, ip_address, software_version` |
| Edge publishes `{edge_id}/status` (retained, QoS 1) | Exists — on startup, every 30 s heartbeat, graceful shutdown, and crash (last-will) |
| API MQTT client subscribes to `+/readings` | Exists |
| API consumes `+/status` messages | **Missing** |
| API endpoint to read edge health | **Missing** |
| Frontend edge status indicator in wizard | **Missing** |

### MQTT status payload (published by edge — no change needed)

```json
{
  "edge_id": "edge-site-001",
  "status": "online",
  "ts": 1716000000000,
  "active_devices": 4,
  "active_plcs": 2,
  "connected_plcs": 2,
  "buffered_rows": 0,
  "config_version": 12
}
```

Offline / last-will payload:
```json
{ "status": "offline", "edge_id": "edge-site-001" }
```

### Changes required

#### API — `mqtt_client.py`

On `_on_connect`, subscribe to `+/status` in addition to `+/readings`:

```python
client.subscribe("+/readings", qos=1)
client.subscribe("+/status",   qos=1)
```

In `_on_message`, route by topic suffix:

- `*/readings` → existing fanout logic (unchanged)
- `*/status`   → new `_handle_status_message()` coroutine

`_handle_status_message(edge_id, payload)`:
- Upsert `edge_status` row: set `status`, `last_seen_at = now()`, `applied_config_version` from payload
- No fan-out needed (the API endpoint reads from DB on demand)

The upsert needs a DB session. The MQTT client currently has no DB access. Two options:

- **Option A (chosen):** Store results in a fast in-memory dict `{edge_id: EdgeStatusSnapshot}` inside `MQTTClient`. The API endpoint reads from this dict, not the DB. The DB `edge_status` table is still upserted asynchronously for persistence across API restarts.
- The in-memory dict is the source of truth for liveness; DB is the fallback on cold start.

#### API — new endpoint

```
GET /sites/{site_id}/edge-status
```

Response:
```json
{
  "edge_id": "edge-site-001",
  "status": "online",
  "last_seen_at": "2026-05-17T10:00:00Z",
  "is_stale": false,
  "applied_config_version": 12,
  "active_devices": 4,
  "connected_plcs": 2
}
```

**Staleness rule:** `is_stale = true` when `last_seen_at` is older than 90 seconds, regardless of `status` field value. 90 s = 3 missed heartbeat cycles (heartbeat interval is 30 s).

**Cold-start fallback:** If in-memory dict has no entry for the edge (API just restarted), read from `edge_status` DB table. Still apply the staleness rule against `last_seen_at`.

**404 rule:** If the site has no `edge_id` configured, return 404.

#### Frontend — wizard Step 3 (PLC Connection)

- On mount, call `GET /sites/{siteId}/edge-status`
- Render a small status badge at the top of the step:
  - Green dot + "Edge online" → all operations enabled
  - Amber dot + "Edge status unknown" (stale or no data) → show warning; test button disabled
  - Red dot + "Edge offline" → show warning; test button disabled
- Re-poll every 30 s while the step is visible (matches heartbeat cadence)

---

## Feature 2 — PLC Connection Test

### Goal

Let the operator verify that the edge can reach a given PLC (by IP and port) before committing to device creation. The test runs at the edge (only the edge is on the plant network) and results are returned to the browser via MQTT request-reply + HTTP polling.

### Precondition

Edge must be online (`is_stale = false`, `status = "online"`) before the test can be triggered. The UI enforces this.

### MQTT topics

| Direction | Topic | Retain | QoS |
|-----------|-------|--------|-----|
| Cloud → Edge | `{edge_id}/cmd/test-connection` | No | 1 |
| Edge → Cloud | `{edge_id}/status/test-result` | No | 1 |

### Request payload (Cloud → Edge)

```json
{
  "test_id": "550e8400-e29b-41d4-a716-446655440000",
  "host": "192.168.1.100",
  "port": 502,
  "timeout_ms": 3000
}
```

### Result payload (Edge → Cloud)

```json
{
  "test_id": "550e8400-e29b-41d4-a716-446655440000",
  "icmp_ok": true,
  "tcp_ok": true,
  "latency_ms": 4,
  "error": null
}
```

`error` is a short string on failure (e.g. `"host unreachable"`, `"port closed"`, `"ping timeout"`), null on success.

### API — new endpoints

```
POST /plc-connections/{connection_id}/test
```

- Looks up connection to get `host`, `port`, `site_id`
- Looks up site to get `edge_id`
- Checks edge is online (in-memory dict); returns `503` if offline
- Generates `test_id = uuid4()`
- Publishes MQTT command to `{edge_id}/cmd/test-connection`
- Stores `{test_id: TestPending(host, port, created_at)}` in in-memory dict (TTL 60 s)
- Returns `202 Accepted` with `{ "test_id": "..." }`

```
GET /plc-connections/{connection_id}/test/{test_id}
```

- Looks up `test_id` in in-memory result store
- Returns one of:

```json
{ "test_id": "...", "status": "pending" }
{ "test_id": "...", "status": "ok",      "icmp_ok": true,  "tcp_ok": true,  "latency_ms": 4,  "error": null }
{ "test_id": "...", "status": "failed",  "icmp_ok": false, "tcp_ok": false, "latency_ms": null, "error": "host unreachable" }
{ "test_id": "...", "status": "timeout", "error": "No response from edge within 30 s" }
```

Timeout logic: if `created_at` is older than 30 s and status is still pending, return `timeout`.

### API — MQTT additions

API MQTT client subscribes to `+/status/test-result` on connect. On message:
- Parse `test_id` from payload
- Find matching pending entry in in-memory dict
- Update entry to completed state (store full result)

### In-memory store design

```python
@dataclass
class TestEntry:
    host: str
    port: int
    created_at: float        # time.time()
    result: dict | None      # None = pending

_test_store: dict[str, TestEntry] = {}
```

A background task in the API (FastAPI lifespan) cleans entries older than 60 s every 30 s. No persistence needed — tests are ephemeral.

### Edge — new subscription

`ConfigSyncService` currently subscribes to one topic (`{edge_id}/config`). Add a second subscription to `{edge_id}/cmd/test-connection` in the same paho client.

In `_on_message`, route by topic:
- `*/config`              → existing config handler (unchanged)
- `*/cmd/test-connection` → new `_handle_test_command(payload)`

`_handle_test_command(payload)`:
1. Parse `test_id`, `host`, `port`, `timeout_ms`
2. Run two checks in sequence:
   - **ICMP**: `subprocess.run(["ping", "-c", "3", "-W", str(timeout_ms // 1000), host])` — capture return code and parse avg RTT
   - **TCP**: `socket.create_connection((host, port), timeout=timeout_ms / 1000)` — measure connect time
3. Publish result to `{edge_id}/status/test-result`

Error handling: if either check raises an exception, set the corresponding `_ok = false` and populate `error`. Always publish a result — never silently drop the command.

### Frontend — test button UX

In the wizard Step 3, each PLC connection card gets a "Test" button (only visible/enabled when edge is online).

Button states:
- Default: "Test Connection"
- In progress: spinner + "Testing…" (polls every 1 s)
- Success: green checkmark + "Reachable — {latency_ms} ms"
- Partial: amber warning + "Ping OK / Port closed" (icmp_ok=true, tcp_ok=false)
- Failure: red X + "Unreachable" + error string
- Timeout: amber + "No response from edge (30 s)"

Result clears after 60 s or when the user edits the host/port.

---

## PRD Additions

### P1-08 → renumber existing: this becomes P1-09

New entries to add:

**P1-07 — Edge Health Indicator**
Dashboard and device setup wizard display a live edge status indicator (Online / Stale / Offline) for each site. Status is derived from the edge's 30-second MQTT heartbeat. An edge that has not sent a heartbeat within 90 seconds is marked Stale regardless of its last known state.
- *AC: Status updates within 35 seconds of an edge going offline.*
- *AC: Wizard Step 3 (PLC Connection) is non-blocking — user can still create a device without a connection test if the edge is offline, but a warning is shown.*

**P2-08 — PLC Tag Browser (future)**
From the device setup PLC step, engineers can browse all discoverable tags from the connected PLC (Modbus holding register scan, EtherNet/IP CIP tag enumeration, OPC-UA node tree). Tags can be selected directly to auto-populate `plc_tag_path` fields. Requires the edge to expose a full tag-scan driver per protocol.
- *Prerequisite: P1-07 (edge online) and a green connection test result before tag scan is initiated.*

Add note to **P0-01**:
> *Connection test (ping + TCP port check) is available in the setup wizard to verify PLC reachability before a device is created. Full tag enumeration is a P2 feature.*

---

## Sequence of Implementation

1. **Edge Health** first — wire `+/status` subscription in API, upsert `edge_status`, expose endpoint, add badge to wizard
2. **Connection Test** — add MQTT command/result topics, new API endpoints, in-memory store, edge handler, test button UX

Feature 2 depends on Feature 1 (uses the in-memory edge status dict and the online-check guard).

---

## Open Questions

| # | Question | Resolution |
|---|----------|------------|
| OQ-A | Should the edge status badge also appear on the Site detail page / dashboard header, not just in the wizard? | Wizard only for now — dashboard badge is a future nice-to-have |
| OQ-B | ICMP (ping) requires root or `CAP_NET_RAW` on Linux. Does the edge container run with this capability? | **Resolved:** Add `cap_add: [NET_RAW]` to `docker-compose.edge.yml`. Acceptable on plant machines. |
| OQ-C | Should `POST /plc-connections/{id}/test` be callable on a connection that hasn't been saved yet? | **Resolved:** Test is only available on saved connections. Keeps implementation simple. |

All open questions resolved. Spec is approved for implementation.

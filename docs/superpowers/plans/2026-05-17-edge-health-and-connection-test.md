# Edge Health Status + PLC Connection Test Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Wire the existing `EdgeStatus` infrastructure to expose real-time edge health to the API and wizard UI, then add an MQTT-based ICMP+TCP connection test that runs at the edge and returns results to the browser via polling.

**Architecture:** The edge already publishes `{edge_id}/status` MQTT retained messages every 30 s; the API just doesn't consume them. Phase 1 wires the subscription, upserts `edge_status` in Postgres, and exposes `GET /sites/{id}/edge-status`. Phase 2 adds a `cmd/test-connection` MQTT command topic — the edge runs ping+TCP and replies on `status/test-result`; the API stores results in-memory keyed by `test_id` and exposes a polling endpoint.

**Tech Stack:** Python 3.11, FastAPI, SQLAlchemy async, paho-mqtt, asyncio, React 18, TypeScript, Tanstack Query

---

## File Map

**Create (new files):**
- `services/api/src/services/edge_status_store.py` — in-memory EdgeStatusStore singleton
- `services/api/src/services/test_store.py` — in-memory TestStore singleton with TTL
- `edge/src/collector/connection_tester.py` — ICMP ping + TCP connect test

**Modify (existing files):**
- `services/api/src/schemas.py` — add `EdgeStatusResponse`, `ConnectionTestResponse`
- `services/api/src/mqtt_client.py` — subscribe to `+/status` + `+/status/test-result`; add `_handle_status`, `_handle_test_result`, `publish_test_command`
- `services/api/src/routers/sites.py` — add `GET /sites/{site_id}/edge-status`
- `services/api/src/routers/plc_connections.py` — add `POST /{id}/test`, `GET /{id}/test/{test_id}`
- `services/api/src/main.py` — start TTL cleanup background task in lifespan
- `edge/src/mqtt/config_sync.py` — subscribe to `{edge_id}/cmd/test-connection`; add test handler
- `edge/docker-compose.edge.yml` — add `cap_add: [NET_RAW]`
- `services/frontend/src/types/index.ts` — add `EdgeStatus`, `ConnectionTestResult` types
- `services/frontend/src/api/sites.ts` — add `getEdgeStatus()`
- `services/frontend/src/pages/DeviceSetup.tsx` — edge status badge + test button

---

## Phase 1 — Edge Health Status

---

### Task 1: EdgeStatusStore service

**Files:**
- Create: `services/api/src/services/__init__.py` (if missing)
- Create: `services/api/src/services/edge_status_store.py`

- [ ] **Step 1: Verify `services/` directory exists**

```bash
ls services/api/src/services/
```

Expected: see `__init__.py`, `config_publisher.py`, `parameter_validation.py`

- [ ] **Step 2: Write the module**

Create `services/api/src/services/edge_status_store.py`:

```python
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Optional

STALE_THRESHOLD_S = 90.0


@dataclass
class EdgeStatusSnapshot:
    edge_id: str
    status: str
    last_seen_at: float          # time.time()
    applied_config_version: Optional[int]
    active_devices: Optional[int]
    connected_plcs: Optional[int]

    @property
    def is_stale(self) -> bool:
        return (time.time() - self.last_seen_at) > STALE_THRESHOLD_S


class EdgeStatusStore:
    def __init__(self) -> None:
        self._data: dict[str, EdgeStatusSnapshot] = {}

    def upsert(self, edge_id: str, payload: dict) -> EdgeStatusSnapshot:
        snap = EdgeStatusSnapshot(
            edge_id=edge_id,
            status=payload.get("status", "unknown"),
            last_seen_at=time.time(),
            applied_config_version=payload.get("config_version"),
            active_devices=payload.get("active_devices"),
            connected_plcs=payload.get("connected_plcs"),
        )
        self._data[edge_id] = snap
        return snap

    def get(self, edge_id: str) -> Optional[EdgeStatusSnapshot]:
        return self._data.get(edge_id)


_store: Optional[EdgeStatusStore] = None


def get_edge_status_store() -> EdgeStatusStore:
    global _store
    if _store is None:
        _store = EdgeStatusStore()
    return _store
```

- [ ] **Step 3: Write tests**

Create `services/api/tests/test_edge_status_store.py`:

```python
import time
import pytest
from src.services.edge_status_store import EdgeStatusStore, STALE_THRESHOLD_S


def test_upsert_and_get():
    store = EdgeStatusStore()
    snap = store.upsert("edge-001", {"status": "online", "config_version": 5,
                                      "active_devices": 3, "connected_plcs": 2})
    assert snap.edge_id == "edge-001"
    assert snap.status == "online"
    assert snap.applied_config_version == 5
    assert snap.active_devices == 3
    assert store.get("edge-001") is snap


def test_get_missing_returns_none():
    store = EdgeStatusStore()
    assert store.get("not-there") is None


def test_is_stale_fresh():
    store = EdgeStatusStore()
    snap = store.upsert("edge-001", {"status": "online"})
    assert not snap.is_stale


def test_is_stale_old(monkeypatch):
    store = EdgeStatusStore()
    snap = store.upsert("edge-001", {"status": "online"})
    monkeypatch.setattr(
        "src.services.edge_status_store.time.time",
        lambda: snap.last_seen_at + STALE_THRESHOLD_S + 1,
    )
    assert snap.is_stale


def test_upsert_overwrites():
    store = EdgeStatusStore()
    store.upsert("edge-001", {"status": "online"})
    store.upsert("edge-001", {"status": "offline"})
    assert store.get("edge-001").status == "offline"
```

- [ ] **Step 4: Run tests**

```bash
cd services/api && python -m pytest tests/test_edge_status_store.py -v
```

Expected: 5 passed.

- [ ] **Step 5: Commit**

```bash
git add services/api/src/services/edge_status_store.py services/api/tests/test_edge_status_store.py
git commit -m "feat(api): add EdgeStatusStore in-memory service"
```

---

### Task 2: Add EdgeStatusResponse schema

**Files:**
- Modify: `services/api/src/schemas.py`

- [ ] **Step 1: Add the schema**

In `services/api/src/schemas.py`, after the `ConfigPushResponse` class, add:

```python
# ── Edge status ───────────────────────────────────────────────────────────────

class EdgeStatusResponse(BaseModel):
    edge_id:                 str
    status:                  str           # "online" | "offline" | "unknown"
    last_seen_at:            Optional[datetime]
    is_stale:                bool
    applied_config_version:  Optional[int]
    active_devices:          Optional[int]
    connected_plcs:          Optional[int]
```

Ensure `Optional` is already imported (it is — line 12 of existing schemas.py).

- [ ] **Step 2: Commit**

```bash
git add services/api/src/schemas.py
git commit -m "feat(api): add EdgeStatusResponse schema"
```

---

### Task 3: Extend MQTTClient — subscribe to `+/status` and handle messages

**Files:**
- Modify: `services/api/src/mqtt_client.py`

This task adds the `+/status` subscription, routes it in `_on_message`, and writes `_handle_status` which updates the in-memory store and upserts the DB row.

- [ ] **Step 1: Add subscription in `_on_connect`**

In `mqtt_client.py`, find the `_on_connect` method. After the line:
```python
client.subscribe("+/readings", qos=1)
```
add:
```python
client.subscribe("+/status", qos=1)
log.info("api_mqtt.connected", subscribed="+/readings, +/status")
```

Remove the old `log.info("api_mqtt.connected", subscribed="+/readings")` line.

- [ ] **Step 2: Route status messages in `_on_message`**

Replace the existing `_on_message` method body with:

```python
def _on_message(
    self,
    client: paho.Client,
    userdata: object,
    msg: paho.MQTTMessage,
) -> None:
    if self._loop is None:
        return
    topic: str = msg.topic
    if topic.endswith("/status/test-result"):
        asyncio.run_coroutine_threadsafe(
            self._handle_test_result(msg.payload), self._loop
        )
    elif topic.endswith("/status"):
        edge_id = topic.split("/")[0]
        asyncio.run_coroutine_threadsafe(
            self._handle_status(edge_id, msg.payload), self._loop
        )
    else:
        asyncio.run_coroutine_threadsafe(
            self._fanout(msg.payload), self._loop
        )
```

Note: `+/status` wildcard matches only `{edge_id}/status` (one level before), NOT `{edge_id}/status/test-result` (two levels), so paho never delivers test-results here — the `elif` is a safety guard.

- [ ] **Step 3: Add `_handle_status` coroutine**

Add this method to `MQTTClient` after `_fanout`:

```python
async def _handle_status(self, edge_id: str, payload: bytes) -> None:
    """Update in-memory EdgeStatusStore and upsert edge_status DB row."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        log.warning("api_mqtt.status_parse_error", edge_id=edge_id)
        return

    from .services.edge_status_store import get_edge_status_store
    snap = get_edge_status_store().upsert(edge_id, data)

    # Persist for cold-start recovery
    from datetime import datetime, timezone
    from .database import AsyncSessionLocal
    from .models import EdgeStatus
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    last_seen = datetime.fromtimestamp(snap.last_seen_at, tz=timezone.utc)
    stmt = pg_insert(EdgeStatus).values(
        edge_id=edge_id,
        status=snap.status,
        last_seen_at=last_seen,
        applied_config_version=snap.applied_config_version,
    ).on_conflict_do_update(
        index_elements=["edge_id"],
        set_={
            "status": snap.status,
            "last_seen_at": last_seen,
            "applied_config_version": snap.applied_config_version,
        },
    )
    try:
        async with AsyncSessionLocal() as session:
            await session.execute(stmt)
            await session.commit()
    except Exception as exc:
        log.warning("api_mqtt.status_db_upsert_failed", edge_id=edge_id, error=str(exc))

    log.debug("api_mqtt.edge_status_updated", edge_id=edge_id, status=snap.status)
```

Also add a stub for `_handle_test_result` (needed by the router in `_on_message` — Phase 2 will fill it):

```python
async def _handle_test_result(self, payload: bytes) -> None:
    """Populated in Task 9 (Phase 2)."""
    pass
```

- [ ] **Step 4: Restart API and verify log output**

```bash
docker compose restart api
docker compose logs api -f --tail=50
```

Expected: When the edge heartbeats, you should see:
```
api_mqtt.edge_status_updated edge_id=edge-site-001 status=online
```

- [ ] **Step 5: Commit**

```bash
git add services/api/src/mqtt_client.py
git commit -m "feat(api): subscribe to +/status MQTT topic and upsert EdgeStatus"
```

---

### Task 4: Add `GET /sites/{site_id}/edge-status` endpoint

**Files:**
- Modify: `services/api/src/routers/sites.py`

- [ ] **Step 1: Add imports to sites.py**

At the top of `services/api/src/routers/sites.py`, extend the existing imports:

```python
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..database import get_db
from ..models import EdgeStatus, Site
from ..mqtt_client import MQTTClient, get_mqtt_client
from ..schemas import EdgeStatusResponse, SiteCreate, SiteDetailResponse, SiteResponse
from ..services.edge_status_store import get_edge_status_store
```

- [ ] **Step 2: Add the endpoint**

Append to `services/api/src/routers/sites.py`:

```python
@router.get(
    "/{site_id}/edge-status",
    response_model=EdgeStatusResponse,
    summary="Get live edge health status for a site",
)
async def get_edge_status(
    site_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
) -> EdgeStatusResponse:
    result = await db.execute(select(Site).where(Site.id == site_id))
    site = result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found")

    edge_id = site.edge_id

    # Prefer the in-memory store (updated live from MQTT)
    snap = get_edge_status_store().get(edge_id)
    if snap is not None:
        return EdgeStatusResponse(
            edge_id=edge_id,
            status=snap.status,
            last_seen_at=datetime.fromtimestamp(snap.last_seen_at, tz=timezone.utc),
            is_stale=snap.is_stale,
            applied_config_version=snap.applied_config_version,
            active_devices=snap.active_devices,
            connected_plcs=snap.connected_plcs,
        )

    # Cold-start fallback: read from DB
    db_result = await db.execute(
        select(EdgeStatus).where(EdgeStatus.edge_id == edge_id)
    )
    row = db_result.scalar_one_or_none()
    if row is None:
        return EdgeStatusResponse(
            edge_id=edge_id,
            status="unknown",
            last_seen_at=None,
            is_stale=True,
            applied_config_version=None,
            active_devices=None,
            connected_plcs=None,
        )

    last_seen = row.last_seen_at
    is_stale = (
        (datetime.now(timezone.utc) - last_seen).total_seconds() > 90
        if last_seen else True
    )
    return EdgeStatusResponse(
        edge_id=edge_id,
        status=row.status,
        last_seen_at=last_seen,
        is_stale=is_stale,
        applied_config_version=row.applied_config_version,
        active_devices=None,
        connected_plcs=None,
    )
```

- [ ] **Step 3: Verify with curl**

```bash
SITE_ID=$(docker exec pm_postgres psql -U pm_user -d predictive_maintenance -t -A -c "SELECT id FROM sites LIMIT 1;")
curl -s http://localhost/api/v1/sites/$SITE_ID/edge-status | python3 -m json.tool
```

Expected: JSON with `edge_id`, `status`, `is_stale`, `last_seen_at`.

- [ ] **Step 4: Commit**

```bash
git add services/api/src/routers/sites.py
git commit -m "feat(api): add GET /sites/{id}/edge-status endpoint"
```

---

### Task 5: Frontend — EdgeStatus type and API client

**Files:**
- Modify: `services/frontend/src/types/index.ts`
- Modify: `services/frontend/src/api/sites.ts`

- [ ] **Step 1: Add EdgeStatus type**

In `services/frontend/src/types/index.ts`, after the `Site` interface, add:

```typescript
export interface EdgeStatus {
  edge_id: string
  status: 'online' | 'offline' | 'unknown'
  last_seen_at: string | null
  is_stale: boolean
  applied_config_version: number | null
  active_devices: number | null
  connected_plcs: number | null
}

export interface ConnectionTestResult {
  test_id: string
  status: 'pending' | 'ok' | 'failed' | 'timeout'
  icmp_ok?: boolean
  tcp_ok?: boolean
  latency_ms?: number | null
  error?: string | null
}
```

- [ ] **Step 2: Add getEdgeStatus API call**

Replace the full contents of `services/frontend/src/api/sites.ts` with:

```typescript
import client from './client'
import type { EdgeStatus, Site, SiteCreatePayload } from '../types'

export const sitesApi = {
  list: () =>
    client.get<Site[]>('/sites').then((r) => r.data),

  get: (id: string) =>
    client.get<Site>(`/sites/${id}`).then((r) => r.data),

  create: (payload: SiteCreatePayload) =>
    client.post<Site>('/sites', payload).then((r) => r.data),

  delete: (id: string) =>
    client.delete(`/sites/${id}`).then((r) => r.data),

  getEdgeStatus: (siteId: string) =>
    client
      .get<EdgeStatus>(`/sites/${siteId}/edge-status`)
      .then((r) => r.data),
}
```

- [ ] **Step 3: Commit**

```bash
git add services/frontend/src/types/index.ts services/frontend/src/api/sites.ts
git commit -m "feat(frontend): add EdgeStatus type and getEdgeStatus API call"
```

---

### Task 6: Frontend — edge status badge in wizard Step 3

**Files:**
- Modify: `services/frontend/src/pages/DeviceSetup.tsx`

This adds an edge status indicator at the top of Step 3. It polls every 30 s and gates the test button (added in Task 15) behind an online check.

- [ ] **Step 1: Add the useQuery for edge status**

In `DeviceSetup.tsx`, find the existing queries block (around line 341 where `plcConnections` is fetched). Add:

```typescript
import type { EdgeStatus } from '../types'
import { sitesApi } from '../api/sites'
```

Add to the queries section:

```typescript
const { data: edgeStatus } = useQuery<EdgeStatus>({
  queryKey: ['edge-status', siteId],
  queryFn: () => sitesApi.getEdgeStatus(siteId!),
  enabled: !!siteId && step === 'plc',
  refetchInterval: 30_000,
})
```

- [ ] **Step 2: Add helper and badge component**

Above the `StepIndicator` function, add:

```typescript
// ── Edge status badge ─────────────────────────────────────────────────────────

function edgeStatusColor(status: EdgeStatus | undefined): string {
  if (!status || status.is_stale) return 'var(--warn, #d97706)'
  if (status.status === 'online') return 'var(--primary)'
  return 'var(--danger, #ef4444)'
}

function edgeStatusLabel(status: EdgeStatus | undefined): string {
  if (!status) return 'Checking edge…'
  if (status.is_stale) return 'Edge status unknown (stale)'
  if (status.status === 'online') return 'Edge online'
  return 'Edge offline'
}

function isEdgeOnline(status: EdgeStatus | undefined): boolean {
  return !!status && status.status === 'online' && !status.is_stale
}
```

- [ ] **Step 3: Render the badge in Step 3**

Find the Step 3 render block (the `{step === 'plc' && (` block). Immediately after the opening `<div className="fade-up-1">`, add the badge before the heading:

```tsx
{/* Edge status badge */}
<div
  style={{
    display: 'flex',
    alignItems: 'center',
    gap: 8,
    marginBottom: 16,
    padding: '8px 14px',
    background: 'var(--surface)',
    border: `1px solid ${edgeStatusColor(edgeStatus)}`,
    borderRadius: 'var(--radius-sm)',
    fontSize: 12,
  }}
>
  <div
    style={{
      width: 8,
      height: 8,
      borderRadius: '50%',
      background: edgeStatusColor(edgeStatus),
      flexShrink: 0,
    }}
  />
  <span style={{ color: edgeStatusColor(edgeStatus), fontWeight: 500 }}>
    {edgeStatusLabel(edgeStatus)}
  </span>
  {edgeStatus?.applied_config_version && (
    <span style={{ color: 'var(--text-light)', marginLeft: 'auto', fontFamily: 'var(--font-mono)', fontSize: 11 }}>
      config v{edgeStatus.applied_config_version}
    </span>
  )}
</div>
```

- [ ] **Step 4: Export `isEdgeOnline` for use by the test button (Task 15)**

`isEdgeOnline` is already a module-level function — it will be available in Task 15 within the same file.

- [ ] **Step 5: Start dev server and verify badge**

```bash
cd services/frontend && npm run dev
```

Open the wizard → reach Step 3. The badge should show the edge status. If the edge is running, it should be green within 35 s of startup.

- [ ] **Step 6: Commit**

```bash
git add services/frontend/src/pages/DeviceSetup.tsx
git commit -m "feat(frontend): show edge status badge in wizard PLC step"
```

---

## Phase 2 — PLC Connection Test

---

### Task 7: TestStore service with TTL cleanup

**Files:**
- Create: `services/api/src/services/test_store.py`

- [ ] **Step 1: Write the module**

Create `services/api/src/services/test_store.py`:

```python
from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

PENDING_TIMEOUT_S = 30.0
ENTRY_TTL_S = 60.0


@dataclass
class TestEntry:
    test_id: str
    host: str
    port: int
    created_at: float = field(default_factory=time.time)
    result: Optional[dict] = None         # None = still pending

    @property
    def is_pending(self) -> bool:
        return self.result is None

    @property
    def is_timed_out(self) -> bool:
        return self.is_pending and (time.time() - self.created_at) > PENDING_TIMEOUT_S


class TestStore:
    def __init__(self) -> None:
        self._data: dict[str, TestEntry] = {}

    def create(self, host: str, port: int) -> str:
        test_id = str(uuid.uuid4())
        self._data[test_id] = TestEntry(test_id=test_id, host=host, port=port)
        return test_id

    def complete(self, test_id: str, result: dict) -> None:
        if test_id in self._data:
            self._data[test_id].result = result

    def get(self, test_id: str) -> Optional[TestEntry]:
        return self._data.get(test_id)

    def purge_expired(self) -> int:
        """Remove entries older than ENTRY_TTL_S. Returns count removed."""
        now = time.time()
        expired = [tid for tid, e in self._data.items()
                   if (now - e.created_at) > ENTRY_TTL_S]
        for tid in expired:
            del self._data[tid]
        return len(expired)


_store: Optional[TestStore] = None


def get_test_store() -> TestStore:
    global _store
    if _store is None:
        _store = TestStore()
    return _store
```

- [ ] **Step 2: Write tests**

Create `services/api/tests/test_test_store.py`:

```python
import time
import pytest
from src.services.test_store import TestStore, PENDING_TIMEOUT_S, ENTRY_TTL_S


def test_create_returns_uuid_string():
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    assert isinstance(tid, str) and len(tid) == 36


def test_pending_entry_has_no_result():
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    entry = store.get(tid)
    assert entry is not None
    assert entry.is_pending
    assert not entry.is_timed_out


def test_complete_sets_result():
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    store.complete(tid, {"icmp_ok": True, "tcp_ok": True, "latency_ms": 4, "error": None})
    entry = store.get(tid)
    assert not entry.is_pending
    assert entry.result["icmp_ok"] is True


def test_complete_unknown_test_id_is_noop():
    store = TestStore()
    store.complete("no-such-id", {"icmp_ok": True})   # must not raise


def test_get_missing_returns_none():
    store = TestStore()
    assert store.get("ghost") is None


def test_is_timed_out(monkeypatch):
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    entry = store.get(tid)
    monkeypatch.setattr(
        "src.services.test_store.time.time",
        lambda: entry.created_at + PENDING_TIMEOUT_S + 1,
    )
    assert entry.is_timed_out


def test_purge_expired(monkeypatch):
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    entry = store.get(tid)
    monkeypatch.setattr(
        "src.services.test_store.time.time",
        lambda: entry.created_at + ENTRY_TTL_S + 1,
    )
    removed = store.purge_expired()
    assert removed == 1
    assert store.get(tid) is None
```

- [ ] **Step 3: Run tests**

```bash
cd services/api && python -m pytest tests/test_test_store.py -v
```

Expected: 7 passed.

- [ ] **Step 4: Commit**

```bash
git add services/api/src/services/test_store.py services/api/tests/test_test_store.py
git commit -m "feat(api): add TestStore in-memory service with TTL cleanup"
```

---

### Task 8: Add connection test schemas

**Files:**
- Modify: `services/api/src/schemas.py`

- [ ] **Step 1: Add schemas**

In `services/api/src/schemas.py`, after `EdgeStatusResponse`, add:

```python
# ── Connection test ───────────────────────────────────────────────────────────

class ConnectionTestAccepted(BaseModel):
    test_id: str
    status: str = "pending"


class ConnectionTestResult(BaseModel):
    test_id: str
    status: str                   # "pending" | "ok" | "failed" | "timeout"
    icmp_ok: Optional[bool] = None
    tcp_ok: Optional[bool] = None
    latency_ms: Optional[float] = None
    error: Optional[str] = None
```

- [ ] **Step 2: Commit**

```bash
git add services/api/src/schemas.py
git commit -m "feat(api): add ConnectionTestAccepted and ConnectionTestResult schemas"
```

---

### Task 9: Extend MQTTClient — test-result subscription and publish command

**Files:**
- Modify: `services/api/src/mqtt_client.py`

- [ ] **Step 1: Add `+/status/test-result` subscription in `_on_connect`**

In `_on_connect`, after the existing subscriptions, add:

```python
client.subscribe("+/status/test-result", qos=1)
log.info("api_mqtt.connected", subscribed="+/readings, +/status, +/status/test-result")
```

Remove the previous `log.info` added in Task 3.

- [ ] **Step 2: Replace the `_handle_test_result` stub with the real implementation**

Replace the stub added in Task 3 with:

```python
async def _handle_test_result(self, payload: bytes) -> None:
    """Store the edge test result so the polling endpoint can return it."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        log.warning("api_mqtt.test_result_parse_error")
        return

    test_id = data.get("test_id")
    if not test_id:
        log.warning("api_mqtt.test_result_missing_test_id")
        return

    from .services.test_store import get_test_store
    get_test_store().complete(test_id, {
        "icmp_ok":    data.get("icmp_ok"),
        "tcp_ok":     data.get("tcp_ok"),
        "latency_ms": data.get("latency_ms"),
        "error":      data.get("error"),
    })
    log.info("api_mqtt.test_result_received", test_id=test_id,
             icmp_ok=data.get("icmp_ok"), tcp_ok=data.get("tcp_ok"))
```

- [ ] **Step 3: Add `publish_test_command` method**

Add to `MQTTClient` after `publish_config`:

```python
def publish_test_command(
    self,
    edge_id: str,
    test_id: str,
    host: str,
    port: int,
    timeout_ms: int,
) -> bool:
    """
    Send a one-shot (non-retained) test command to the edge.
    Returns True if the publish was accepted by paho.
    """
    if self._client is None or not self._connected.is_set():
        log.error("api_mqtt.test_command_no_connection", edge_id=edge_id)
        return False

    payload = json.dumps({
        "test_id":    test_id,
        "host":       host,
        "port":       port,
        "timeout_ms": timeout_ms,
    })
    info = self._client.publish(
        topic   = f"{edge_id}/cmd/test-connection",
        payload = payload,
        qos     = 1,
        retain  = False,
    )
    if info.rc == paho.MQTT_ERR_SUCCESS:
        log.info("api_mqtt.test_command_published",
                 edge_id=edge_id, test_id=test_id, host=host, port=port)
        return True
    log.error("api_mqtt.test_command_publish_failed", edge_id=edge_id, rc=info.rc)
    return False
```

- [ ] **Step 4: Commit**

```bash
git add services/api/src/mqtt_client.py
git commit -m "feat(api): add test-result MQTT subscription and publish_test_command"
```

---

### Task 10: Add TTL cleanup background task in main.py lifespan

**Files:**
- Modify: `services/api/src/main.py`

- [ ] **Step 1: Add the cleanup loop and wire it into lifespan**

In `services/api/src/main.py`, replace the `lifespan` function with:

```python
import asyncio as _asyncio   # avoid shadowing

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    settings = get_settings()
    configure_logging(settings.log_level)

    log.info(
        "api.starting",
        mqtt   = f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
        influx = settings.influxdb_url,
    )

    mqtt = await init_mqtt_client(settings)
    if not mqtt.is_connected:
        log.error(
            "api.mqtt_not_connected",
            broker=f"{settings.mqtt_broker_host}:{settings.mqtt_broker_port}",
            hint="Check MQTT_USERNAME is not set to edge credentials in shared .env",
        )
    log.info("api.mqtt_ready", connected=mqtt.is_connected)

    # Start TTL cleanup for connection test store (runs every 30 s)
    from .services.test_store import get_test_store

    async def _cleanup_loop() -> None:
        store = get_test_store()
        while True:
            await _asyncio.sleep(30)
            removed = store.purge_expired()
            if removed:
                log.debug("test_store.purged", count=removed)

    cleanup_task = _asyncio.create_task(_cleanup_loop(), name="test-store-cleanup")

    yield   # ← app is running

    cleanup_task.cancel()
    try:
        await cleanup_task
    except _asyncio.CancelledError:
        pass

    log.info("api.shutting_down")
    await shutdown_mqtt_client()
    await engine.dispose()
    log.info("api.stopped")
```

- [ ] **Step 2: Verify API starts cleanly**

```bash
docker compose restart api && docker compose logs api --tail=30 -f
```

Expected: API starts with no errors, `api.mqtt_ready` logged.

- [ ] **Step 3: Commit**

```bash
git add services/api/src/main.py
git commit -m "feat(api): start TTL cleanup background task for test store in lifespan"
```

---

### Task 11: Add connection test API endpoints

**Files:**
- Modify: `services/api/src/routers/plc_connections.py`

- [ ] **Step 1: Add imports**

At the top of `plc_connections.py`, add to the existing schema imports:

```python
from ..schemas import (
    ConfigPushResponse,
    ConnectionTestAccepted,
    ConnectionTestResult,
    PlcConnectionCreate,
    PlcConnectionResponse,
    PlcConnectionUpdate,
)
from ..services.edge_status_store import get_edge_status_store
from ..services.test_store import get_test_store
```

- [ ] **Step 2: Add POST test endpoint**

Append to `plc_connections.py`:

```python
@router.post(
    "/{connection_id}/test",
    response_model=ConnectionTestAccepted,
    status_code=status.HTTP_202_ACCEPTED,
    summary="Trigger a connection test (ICMP + TCP) at the edge",
)
async def trigger_connection_test(
    connection_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    mqtt: MQTTClient = Depends(get_mqtt_client),
):
    """
    Publishes a test command to the edge via MQTT.
    The edge runs ping + TCP connect and publishes the result back.
    Poll GET /{connection_id}/test/{test_id} for the result.
    """
    conn = await _get_or_404(connection_id, db)

    # Resolve edge_id via the site
    site_result = await db.execute(
        select(Site).where(Site.id == conn.site_id)
    )
    site = site_result.scalar_one_or_none()
    if not site:
        raise HTTPException(status_code=404, detail="Site not found for this connection")

    edge_status = get_edge_status_store().get(site.edge_id)
    if edge_status is None or edge_status.status != "online" or edge_status.is_stale:
        raise HTTPException(
            status_code=503,
            detail="Edge is offline or unreachable. Cannot run connection test.",
        )

    test_id = get_test_store().create(str(conn.host), conn.port)

    published = mqtt.publish_test_command(
        edge_id    = site.edge_id,
        test_id    = test_id,
        host       = str(conn.host),
        port       = conn.port,
        timeout_ms = conn.timeout_ms,
    )
    if not published:
        get_test_store().get(test_id)  # entry exists but will timeout naturally
        raise HTTPException(status_code=503, detail="Failed to publish test command to MQTT broker")

    return ConnectionTestAccepted(test_id=test_id)
```

- [ ] **Step 3: Add GET test result endpoint**

```python
@router.get(
    "/{connection_id}/test/{test_id}",
    response_model=ConnectionTestResult,
    summary="Poll for a connection test result",
)
async def get_connection_test_result(
    connection_id: uuid.UUID,
    test_id: str,
    db: AsyncSession = Depends(get_db),
):
    await _get_or_404(connection_id, db)  # validate connection exists

    entry = get_test_store().get(test_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="Test not found or expired")

    if entry.is_timed_out:
        return ConnectionTestResult(
            test_id = test_id,
            status  = "timeout",
            error   = "No response from edge within 30 s",
        )

    if entry.is_pending:
        return ConnectionTestResult(test_id=test_id, status="pending")

    r = entry.result
    overall_ok = r.get("icmp_ok") and r.get("tcp_ok")
    return ConnectionTestResult(
        test_id    = test_id,
        status     = "ok" if overall_ok else "failed",
        icmp_ok    = r.get("icmp_ok"),
        tcp_ok     = r.get("tcp_ok"),
        latency_ms = r.get("latency_ms"),
        error      = r.get("error"),
    )
```

- [ ] **Step 4: Test with curl (requires edge running and connection saved)**

```bash
CONN_ID="<uuid of a saved plc connection>"
# Trigger
curl -s -X POST http://localhost/api/v1/plc-connections/$CONN_ID/test | python3 -m json.tool
# Returns: {"test_id": "...", "status": "pending"}

# Poll (replace TEST_ID)
curl -s http://localhost/api/v1/plc-connections/$CONN_ID/test/$TEST_ID | python3 -m json.tool
```

- [ ] **Step 5: Commit**

```bash
git add services/api/src/routers/plc_connections.py
git commit -m "feat(api): add POST /{id}/test and GET /{id}/test/{test_id} endpoints"
```

---

### Task 12: Edge connection tester module

**Files:**
- Create: `edge/src/collector/connection_tester.py`

- [ ] **Step 1: Write the module**

Create `edge/src/collector/connection_tester.py`:

```python
"""
Run ICMP ping + TCP port check against a PLC host.
Returns a structured dict suitable for publishing as a JSON MQTT message.

Requires CAP_NET_RAW (or root) for ICMP on Linux.
TCP check uses asyncio.open_connection — no extra capabilities needed.
"""
from __future__ import annotations

import asyncio
import re
import subprocess
import time
from typing import Optional

import structlog

log = structlog.get_logger(__name__)


async def run_connection_test(host: str, port: int, timeout_ms: int) -> dict:
    timeout_s = timeout_ms / 1000.0
    icmp_ok, icmp_latency, icmp_error = await _ping(host, timeout_s)
    tcp_ok, tcp_latency, tcp_error = await _tcp_check(host, port, timeout_s)

    latency = tcp_latency if tcp_latency is not None else icmp_latency
    error = None if (icmp_ok and tcp_ok) else (tcp_error or icmp_error)

    log.info(
        "connection_test.done",
        host=host, port=port,
        icmp_ok=icmp_ok, tcp_ok=tcp_ok, latency_ms=latency,
    )
    return {
        "icmp_ok":    icmp_ok,
        "tcp_ok":     tcp_ok,
        "latency_ms": latency,
        "error":      error,
    }


async def _ping(host: str, timeout_s: float) -> tuple[bool, Optional[float], Optional[str]]:
    wait = max(1, int(timeout_s))
    try:
        loop = asyncio.get_running_loop()
        result = await asyncio.wait_for(
            loop.run_in_executor(
                None,
                lambda: subprocess.run(
                    ["ping", "-c", "3", "-W", str(wait), host],
                    capture_output=True,
                    text=True,
                ),
            ),
            timeout=timeout_s + 5,
        )
        if result.returncode != 0:
            return False, None, "host unreachable"
        # Parse avg RTT from: rtt min/avg/max/mdev = X/Y/Z/W ms
        match = re.search(r"rtt .* = [\d.]+/([\d.]+)/", result.stdout)
        latency = round(float(match.group(1)), 1) if match else None
        return True, latency, None
    except asyncio.TimeoutError:
        return False, None, "ping timeout"
    except FileNotFoundError:
        return False, None, "ping command not found"
    except Exception as exc:
        return False, None, str(exc)


async def _tcp_check(
    host: str, port: int, timeout_s: float
) -> tuple[bool, Optional[float], Optional[str]]:
    t0 = time.perf_counter()
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port),
            timeout=timeout_s,
        )
        elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
        writer.close()
        try:
            await writer.wait_closed()
        except Exception:
            pass
        return True, elapsed_ms, None
    except asyncio.TimeoutError:
        return False, None, "port connect timeout"
    except ConnectionRefusedError:
        return False, None, "port closed"
    except OSError as exc:
        return False, None, str(exc)
```

- [ ] **Step 2: Commit**

```bash
git add edge/src/collector/connection_tester.py
git commit -m "feat(edge): add connection_tester module (ICMP ping + TCP check)"
```

---

### Task 13: Wire edge ConfigSyncService for test commands

**Files:**
- Modify: `edge/src/mqtt/config_sync.py`

- [ ] **Step 1: Add test-connection subscription in `_on_connect`**

In `config_sync.py`, find `_on_connect`. After:

```python
client.subscribe(topic, qos=1)
log.info("config_sync.subscribed", topic=topic)
```

add:

```python
test_topic = f"{self._edge_id}/cmd/test-connection"
client.subscribe(test_topic, qos=1)
log.info("config_sync.subscribed", topic=test_topic)
```

- [ ] **Step 2: Route test commands in `_on_message`**

Replace the existing `_on_message` method:

```python
def _on_message(
    self,
    client: paho.Client,
    userdata: object,
    msg: paho.MQTTMessage,
) -> None:
    if msg.topic == f"{self._edge_id}/cmd/test-connection":
        self._handle_test_command(msg.payload)
    else:
        # Config topic — existing logic
        if not msg.payload:
            log.warning("config_sync.empty_payload")
            return
        try:
            payload = json.loads(msg.payload.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            log.error("config_sync.invalid_json", error=str(exc))
            return
        if "config_version" not in payload or "devices" not in payload:
            log.error(
                "config_sync.missing_required_fields",
                received_keys=list(payload.keys()),
            )
            return
        incoming_version: int = payload["config_version"]
        if incoming_version <= self._current_version:
            log.debug(
                "config_sync.version_stale",
                incoming=incoming_version,
                current=self._current_version,
            )
            return
        log.info(
            "config_sync.new_config",
            version=incoming_version,
            previous=self._current_version,
            device_count=len(payload.get("devices", [])),
        )
        self._current_version = incoming_version
        if self._loop:
            asyncio.run_coroutine_threadsafe(
                self._handle_new_config(payload, incoming_version),
                self._loop,
            )
```

- [ ] **Step 3: Add `_handle_test_command` and `_run_and_publish_test`**

Add these two methods to `ConfigSyncService`:

```python
def _handle_test_command(self, payload: bytes) -> None:
    """Called from paho thread — schedule the async test runner."""
    try:
        data = json.loads(payload.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        log.error("config_sync.test_command_invalid_json")
        return

    test_id = data.get("test_id")
    host    = data.get("host")
    port    = int(data.get("port", 502))
    timeout_ms = int(data.get("timeout_ms", 3000))

    if not test_id or not host:
        log.error("config_sync.test_command_missing_fields", data=data)
        return

    log.info("config_sync.test_command_received", test_id=test_id, host=host, port=port)

    if self._loop:
        asyncio.run_coroutine_threadsafe(
            self._run_and_publish_test(test_id, host, port, timeout_ms),
            self._loop,
        )

async def _run_and_publish_test(
    self, test_id: str, host: str, port: int, timeout_ms: int
) -> None:
    from ..collector.connection_tester import run_connection_test
    result = await run_connection_test(host, port, timeout_ms)

    payload_str = json.dumps({"test_id": test_id, **result})

    if self._client is not None:
        self._client.publish(
            f"{self._edge_id}/status/test-result",
            payload_str,
            qos=1,
            retain=False,
        )
        log.info(
            "config_sync.test_result_published",
            test_id=test_id,
            icmp_ok=result.get("icmp_ok"),
            tcp_ok=result.get("tcp_ok"),
        )
    else:
        log.error("config_sync.test_result_publish_failed_no_client", test_id=test_id)
```

- [ ] **Step 4: Rebuild edge container and verify**

```bash
docker compose -f edge/docker-compose.edge.yml build
docker compose -f edge/docker-compose.edge.yml up -d
docker compose -f edge/docker-compose.edge.yml logs -f --tail=40
```

Expected: Logs show `config_sync.subscribed` for both the config topic and `cmd/test-connection`.

- [ ] **Step 5: Commit**

```bash
git add edge/src/mqtt/config_sync.py
git commit -m "feat(edge): handle cmd/test-connection MQTT commands in ConfigSyncService"
```

---

### Task 14: Add NET_RAW capability to docker-compose.edge.yml

**Files:**
- Modify: `edge/docker-compose.edge.yml`

- [ ] **Step 1: Add cap_add**

In `edge/docker-compose.edge.yml`, add `cap_add` to the `edge_collector` service, after the `volumes` block:

```yaml
    cap_add:
      - NET_RAW          # required for ICMP ping in connection test
```

The full service definition becomes:

```yaml
services:

  edge_collector:
    build:
      context: .
      dockerfile: Dockerfile
    container_name: pm_edge
    env_file: .env
    environment:
      EDGE_ID: ${EDGE_ID}
      MQTT_BROKER_HOST: ${MQTT_BROKER_HOST}
      MQTT_BROKER_PORT: 8883
      MQTT_USE_TLS: "true"
      MQTT_USERNAME: ${MQTT_USERNAME}
      MQTT_PASSWORD: ${MQTT_PASSWORD}
      MQTT_CA_CERT_PATH: /app/certs/ca.crt
      LOG_LEVEL: ${LOG_LEVEL:-INFO}
    volumes:
      - ./config:/app/config:ro
      - ./certs:/app/certs:ro
      - edge_cache:/app/data
    cap_add:
      - NET_RAW
    restart: unless-stopped
    network_mode: host
```

- [ ] **Step 2: Redeploy edge and verify ping works**

```bash
docker compose -f edge/docker-compose.edge.yml up -d --force-recreate
docker exec pm_edge ping -c 1 8.8.8.8
```

Expected: `1 packets transmitted, 1 received` (or similar, depending on plant network access to 8.8.8.8).

- [ ] **Step 3: Commit**

```bash
git add edge/docker-compose.edge.yml
git commit -m "chore(edge): add NET_RAW capability for ICMP ping in connection test"
```

---

### Task 15: Frontend — test button UX in wizard Step 3

**Files:**
- Modify: `services/frontend/src/pages/DeviceSetup.tsx`

- [ ] **Step 1: Add connection test API functions**

In `services/frontend/src/api/plcConnections.ts`, update the type import at the top from:

```typescript
import type {
  PlcConnection,
  PlcConnectionCreatePayload,
  PlcConnectionUpdatePayload,
  ConfigPushResponse,
} from '../types'
```

to:

```typescript
import type {
  PlcConnection,
  PlcConnectionCreatePayload,
  PlcConnectionUpdatePayload,
  ConfigPushResponse,
  ConnectionTestResult,
} from '../types'
```

Then add to the `plcConnectionsApi` object after the existing `pushConfig` method:

```typescript
  /** Trigger a connection test (ICMP + TCP) at the edge. Returns test_id. */
  triggerTest: (id: string) =>
    client
      .post<{ test_id: string; status: string }>(`/plc-connections/${id}/test`)
      .then((r) => r.data),

  /** Poll for the result of a previously triggered test. */
  pollTestResult: (connectionId: string, testId: string) =>
    client
      .get<ConnectionTestResult>(`/plc-connections/${connectionId}/test/${testId}`)
      .then((r) => r.data),
```

- [ ] **Step 2: Add per-connection test state to wizard**

In `DeviceSetup.tsx`, add new state inside the `DeviceSetup` component:

```typescript
// test_id keyed by connection.id
const [testIds, setTestIds] = useState<Record<string, string>>({})
// latest polled result keyed by connection.id
const [testResults, setTestResults] = useState<Record<string, ConnectionTestResult>>({})
// polling interval ref keyed by connection.id
const pollRefs = React.useRef<Record<string, ReturnType<typeof setInterval>>>({})
```

Add import at top: `import type { ConnectionTestResult } from '../types'`

- [ ] **Step 3: Add triggerTest handler**

Inside `DeviceSetup`, add:

```typescript
const handleTriggerTest = async (conn: PlcConnection) => {
  try {
    const { test_id } = await plcConnectionsApi.triggerTest(conn.id)
    setTestIds((prev) => ({ ...prev, [conn.id]: test_id }))
    setTestResults((prev) => ({ ...prev, [conn.id]: { test_id, status: 'pending' } }))

    // Poll every 1 s, stop on result or after 32 s
    const startedAt = Date.now()
    const interval = setInterval(async () => {
      try {
        const result = await plcConnectionsApi.pollTestResult(conn.id, test_id)
        setTestResults((prev) => ({ ...prev, [conn.id]: result }))
        if (result.status !== 'pending' || Date.now() - startedAt > 32_000) {
          clearInterval(interval)
          delete pollRefs.current[conn.id]
        }
      } catch {
        clearInterval(interval)
        delete pollRefs.current[conn.id]
      }
    }, 1000)
    pollRefs.current[conn.id] = interval
  } catch (err: any) {
    const msg = err?.response?.data?.detail ?? 'Failed to start test'
    setTestResults((prev) => ({
      ...prev,
      [conn.id]: { test_id: '', status: 'failed', error: msg },
    }))
  }
}

// Clean up polling intervals on unmount
React.useEffect(() => {
  return () => {
    Object.values(pollRefs.current).forEach(clearInterval)
  }
}, [])
```

- [ ] **Step 4: Add test result display helper**

Add above the `StepIndicator` function:

```typescript
function TestResultBadge({ result }: { result: ConnectionTestResult | undefined }) {
  if (!result) return null

  const colorMap: Record<string, string> = {
    pending: 'var(--text-muted)',
    ok:      'var(--primary)',
    failed:  'var(--danger, #ef4444)',
    timeout: 'var(--warn, #d97706)',
  }
  const labelMap: Record<string, string> = {
    pending: 'Testing…',
    ok:      `OK — ${result.latency_ms != null ? `${result.latency_ms} ms` : 'reachable'}`,
    failed:  result.error ?? 'Unreachable',
    timeout: 'No response from edge (30 s)',
  }

  const color = colorMap[result.status] ?? 'var(--text-muted)'

  return (
    <div style={{ marginTop: 8, fontSize: 11, color, display: 'flex', gap: 6, alignItems: 'center' }}>
      {result.status === 'pending' && (
        <span style={{ display: 'inline-block', width: 8, height: 8, borderRadius: '50%',
                       background: color, animation: 'pulse 1s infinite' }} />
      )}
      {result.status === 'ok' && <span>✓</span>}
      {(result.status === 'failed' || result.status === 'timeout') && <span>✗</span>}
      <span>{labelMap[result.status]}</span>
      {result.status === 'ok' && result.icmp_ok && result.tcp_ok && (
        <span style={{ color: 'var(--text-light)', fontFamily: 'var(--font-mono)' }}>
          ping ✓ · port ✓
        </span>
      )}
      {result.status === 'ok' && result.icmp_ok && !result.tcp_ok && (
        <span style={{ color: 'var(--warn, #d97706)', fontFamily: 'var(--font-mono)' }}>
          ping ✓ · port ✗
        </span>
      )}
    </div>
  )
}
```

- [ ] **Step 5: Add test button to each connection card in Step 3**

In the Step 3 render, find the connection card block (the `plcConnections.map((conn) => (` section). Inside each card `<div>`, after the host/port row, add:

```tsx
<div style={{ marginTop: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
  <button
    disabled={!isEdgeOnline(edgeStatus) || testResults[conn.id]?.status === 'pending'}
    onClick={(e) => { e.stopPropagation(); handleTriggerTest(conn) }}
    style={{
      padding: '4px 12px',
      fontSize: 11,
      background: 'var(--surface2)',
      border: '1px solid var(--border)',
      borderRadius: 'var(--radius-sm)',
      cursor: isEdgeOnline(edgeStatus) ? 'pointer' : 'not-allowed',
      opacity: isEdgeOnline(edgeStatus) ? 1 : 0.4,
      fontFamily: 'var(--font-body)',
      color: 'var(--text-muted)',
    }}
  >
    {testResults[conn.id]?.status === 'pending' ? 'Testing…' : 'Test Connection'}
  </button>
  <TestResultBadge result={testResults[conn.id]} />
</div>
```

- [ ] **Step 6: Verify end-to-end in browser**

```bash
cd services/frontend && npm run dev
```

1. Open wizard → reach Step 3.
2. Verify edge status badge is green (edge must be running).
3. Select a saved PLC connection.
4. Click "Test Connection".
5. Button shows "Testing…", then result appears within ~10 s (if PLC reachable).
6. Stop the edge container: `docker compose -f edge/docker-compose.edge.yml stop`. Badge should turn amber/red within 35 s. Test button should disable.

- [ ] **Step 7: Commit**

```bash
git add services/frontend/src/api/plcConnections.ts services/frontend/src/pages/DeviceSetup.tsx
git commit -m "feat(frontend): add test connection button with ICMP/TCP result display in wizard"
```

---

## Post-implementation checklist

- [ ] Run the integration test script: `bash test/api-plc-connections.sh`
- [ ] Manually verify edge status endpoint while edge is online, offline, and stale
- [ ] Manually verify test result cycles through `pending → ok` (or `failed`) for a real PLC
- [ ] Verify test result returns `timeout` if edge goes offline mid-test
- [ ] Confirm `docker compose logs api` shows no unhandled exceptions during a test cycle

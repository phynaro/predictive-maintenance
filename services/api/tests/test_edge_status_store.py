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
    # upsert must run BEFORE monkeypatch so snap.last_seen_at is a real timestamp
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

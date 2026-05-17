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
    # entry.created_at is set; monkeypatch must come AFTER create
    monkeypatch.setattr(
        "src.services.test_store.time.time",
        lambda: entry.created_at + PENDING_TIMEOUT_S + 1,
    )
    assert entry.is_timed_out


def test_purge_expired(monkeypatch):
    store = TestStore()
    tid = store.create("192.168.1.1", 502)
    entry = store.get(tid)
    # entry.created_at is set; monkeypatch must come AFTER create
    monkeypatch.setattr(
        "src.services.test_store.time.time",
        lambda: entry.created_at + ENTRY_TTL_S + 1,
    )
    removed = store.purge_expired()
    assert removed == 1
    assert store.get(tid) is None

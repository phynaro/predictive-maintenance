from __future__ import annotations

import time
from dataclasses import dataclass, field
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
    plc_statuses: list[dict] = field(default_factory=list)  # [{connection_id, is_connected}]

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
            plc_statuses=payload.get("plc_status", []),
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

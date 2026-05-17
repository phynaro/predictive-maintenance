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

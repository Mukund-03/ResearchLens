"""Bounded process-local cache; callers authorize and lock the active revision first."""
from __future__ import annotations
from collections import OrderedDict
import threading
import time

AssetIdentity = tuple[str, str, str, str, str]


class FigureAssetCache:
    def __init__(self, max_bytes: int = 32 * 1024 * 1024, max_entries: int = 128, ttl: float = 120) -> None:
        self.max_bytes, self.max_entries, self.ttl = max_bytes, max_entries, ttl
        self._items: OrderedDict[AssetIdentity, tuple[float, bytes]] = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()

    def _prune(self) -> None:
        now = time.monotonic()
        for key, (expires, value) in list(self._items.items()):
            if expires <= now:
                self._bytes -= len(value)
                del self._items[key]
        while self._bytes > self.max_bytes or len(self._items) > self.max_entries:
            _, (_, value) = self._items.popitem(last=False)
            self._bytes -= len(value)

    def get(self, key: AssetIdentity) -> bytes | None:
        with self._lock:
            self._prune()
            hit = self._items.get(key)
            if hit is None:
                return None
            self._items.move_to_end(key)
            return hit[1]

    def put(self, key: AssetIdentity, value: bytes) -> None:
        if len(value) > self.max_bytes:
            return
        with self._lock:
            previous = self._items.pop(key, None)
            if previous:
                self._bytes -= len(previous[1])
            self._items[key] = time.monotonic() + self.ttl, value
            self._bytes += len(value)
            self._prune()

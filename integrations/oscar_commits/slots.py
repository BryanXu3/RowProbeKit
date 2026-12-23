"""Minimal order-cache examples. The guard applies within a single process only."""

from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

Invoice = tuple[str, int]


@dataclass(eq=False)
class _Slot:
    value: Invoice | None = None


class OrderCache:
    """Keep the slot identity across a load, including when a key disappears.

    A miss reserves a slot under a lock, then releases the lock for database I/O.
    An invalidation (or capacity eviction) detaches it, even before a value exists.
    In-flight callers may return the snapshot they read, but an obsolete slot can
    never become current again. Concurrent misses may do duplicate work.
    """

    def __init__(self, capacity: int = 8):
        if type(capacity) is not int or capacity <= 0:
            raise ValueError("Expected a positive cache size")
        self.capacity = capacity
        self._cache: OrderedDict[int, _Slot] = OrderedDict()
        self._lock = Lock()
        self.discarded = 0

    def invalidate(self, buyer: int) -> None:
        with self._lock:
            self._cache.pop(buyer, None)

    def _put(self, buyer: int, slot: _Slot) -> None:
        self._cache[buyer] = slot
        self._cache.move_to_end(buyer)
        if len(self._cache) > self.capacity:
            self._cache.popitem(last=False)

    def read(self, buyer: int, load: Callable[[], Invoice]) -> Invoice:
        with self._lock:
            existing = self._cache.get(buyer)
            if existing is not None and existing.value is not None:
                self._cache.move_to_end(buyer)
                return existing.value
            slot = _Slot()
            self._put(buyer, slot)
        try:
            value = load()
        except BaseException:
            with self._lock:
                if self._cache.get(buyer) is slot:
                    del self._cache[buyer]
            raise
        with self._lock:
            if self._cache.get(buyer) is slot:
                slot.value = value
            else:
                self.discarded += 1
        return value


class EvictOnly(OrderCache):
    """Comparison for the usual check, load, store sequence."""

    def read(self, buyer: int, load: Callable[[], Invoice]) -> Invoice:
        with self._lock:
            slot = self._cache.get(buyer)
            if slot is not None and slot.value is not None:
                self._cache.move_to_end(buyer)
                return slot.value
        value = load()
        with self._lock:
            self._put(buyer, _Slot(value))
        return value

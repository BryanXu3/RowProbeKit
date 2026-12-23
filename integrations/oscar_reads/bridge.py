"""Local service boundary. Never infer a row from a request, a display label or an amount."""

from dataclasses import dataclass

from rowprobekit import denied, ok

from .endpoint import make
from .monitor import watch


@dataclass(slots=True)
class Delivery:
    response: tuple
    rows: list
    hits: list
    complete: bool
    selects: int

    def reply(self):
        status, pence, _ = self.response
        if status == "ok" and type(pence) is int:
            return ok({"pence": pence})
        if self.response == ("denied", None, None):
            return denied()
        raise ValueError("Unexpected service response")


class CacheReads:
    """Record successful reads at the service boundary, excluding internal LRU operations."""

    def __init__(self, cache, known):
        self._cache = cache
        self.known = known
        self.hits = []

    def __getitem__(self, key):
        row = self._cache[key]
        alias, _ = row
        self.hits.append(alias if type(alias) is str and alias in self.known else None)
        return row

    def __setitem__(self, key, row):
        self._cache[key] = row


class Queries:
    def __init__(self):
        self.selects = 0

    def __call__(self, execute, sql, params, many, context):
        if sql.lstrip().upper().startswith("SELECT "):
            self.selects += 1
        return execute(sql, params, many, context)


def session(mode, shop, known, *, trace=True):
    """One synchronous, isolated sequence. No transaction, no network, no persistence."""
    from cachetools import LRUCache
    from django.db import connection

    cache = LRUCache(maxsize=8)
    if not trace:
        return make(mode, shop, cache)
    watched = CacheReads(cache, known)
    handle = make(mode, shop, watched)

    def read(request):
        watched.hits = []
        counter = Queries()
        with watch(connection.connection, known) as observed, connection.execute_wrapper(counter):
            response = handle(request)
        return Delivery(response, observed.rows, watched.hits, observed.complete, counter.selects)

    return read

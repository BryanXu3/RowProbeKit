"""Bind a serializer event to its Django cache fill, then follow that entry on a hit."""

from collections import Counter
from contextlib import nullcontext
from dataclasses import dataclass
from itertools import permutations
from types import SimpleNamespace
from unittest.mock import patch

from django.db import connection
from rest_framework.test import APIClient

from ..observer import observe
from ..protocol import Invoice, require
from ..replay import Selects
from . import service

# Each key controls just two switches. No scenario label is supplied to the endpoint.
POLICIES = {
    "shared": (False, False),
    "scoped": (True, False),
    "guarded": (False, True),
    "fixed": (True, True),
}


@dataclass(frozen=True)
class Session:
    warm: Invoice | None
    target: Invoice
    granted: bool


def plan(invoices):
    latest = {}
    for row in sorted(invoices, key=lambda x: x.minute):
        latest[row.buyer] = row
    buyers = [latest[key] for key in sorted(latest)]
    pairs = [(a, b) for a, b in permutations(buyers, 2) if a.pence == b.pence]
    # Keep both buyer marginals, excluding price ties and repeated ordered pairs.
    for offset in range(1, len(pairs)):
        rotated = [(a, b) for (a, _), (_, b) in zip(pairs, pairs[offset:] + pairs[:offset], strict=True)]
        if all(a.pence != b.pence for a, b in rotated) and len(set(rotated)) == len(pairs):
            break
    else:
        raise ValueError("No matched different-price control")
    return offset, {
        "equal": [Session(a, b, True) for a, b in pairs],
        "different": [Session(a, b, True) for a, b in rotated],
        "repeat": [Session(a, a, True) for a in buyers],
        "revoked": [Session(a, a, False) for a in buyers],
        "cold": [Session(None, a, False) for a in buyers],
    }


class Tape:
    """Observe a private LocMemCache. Only the watched run packs a source with the payload."""

    def __init__(self, backend, trace):
        self.backend = backend
        self.trace = trace
        self.event = "skipped"
        self.source = None
        self.wrote = False

    def get(self, key):
        require(self.event == "skipped", "Multiple cache lookups")
        item = self.backend.get(key)
        self.event = "hit" if item is not None else "miss"
        if item is not None and self.trace is not None:
            item, self.source = item
        return item

    def set(self, key, value, timeout):
        require(self.event == "miss" and not self.wrote, "Unmatched cache write")
        self.wrote = True
        if self.trace is not None:
            if len(self.trace.loaded) == 1:
                _, order, buyer, _ = self.trace.loaded[0]
                self.source = self.trace.source(buyer, order, value["pence"])
            value = (value, self.source)
        self.backend.set(key, value, timeout=timeout)


@dataclass(frozen=True)
class Capture:
    status: int
    content: bytes
    cache: str
    selects: int
    wrote: bool
    loaded: int | None
    source: str | None

    @property
    def public(self):
        return self.status, self.content, self.cache, self.selects, self.wrote


def call(row, granted, watched):
    principal = SimpleNamespace(buyer=row.buyer, granted=granted, is_authenticated=True)
    return capture(service.Latest, "/latest/", principal, watched)


def capture(view, path, principal, watched):
    """Run a single request against a Latest view and its private cache."""
    client = APIClient()
    client.force_authenticate(user=principal)
    counter = Selects()
    wrap = observe(view, service.Order) if watched else nullcontext()
    with wrap as trace:
        tape = Tape(service.store, trace)
        connection.connection.set_trace_callback(counter.trace)
        try:
            with connection.execute_wrapper(counter), patch.object(service, "store", tape):
                response = client.get(path, HTTP_ACCEPT="application/json")
        finally:
            connection.connection.set_trace_callback(None)
    require(counter.driver == counter.orm and not counter.unrecognized, "Unexpected SQL")
    require(response["Content-Type"] == "application/json", "Expected a JSON response")
    require(response.status_code in (200, 403), "Unexpected HTTP status")
    if response.status_code == 403:
        require(
            response.content == b'{"detail":"You do not have permission to perform this action."}'
            and not tape.wrote,
            "Unexpected refusal",
        )
    else:
        require(set(response.data) == {"pence"} and type(response.data["pence"]) is int, "Unexpected body")
    return Capture(
        response.status_code,
        response.content,
        tape.event,
        counter.orm,
        tape.wrote,
        len(trace.loaded) if trace is not None else None,
        tape.source,
    )


def session(job, watched):
    store = service.store
    store.clear()
    try:
        warm = None if job.warm is None else call(job.warm, True, watched)
        probe = call(job.target, job.granted, watched)
        return warm, probe
    finally:
        store.clear()


def score(capture, job, *, hide_hit=False):
    """Check only status/body and observed source. No access to the intervention or cache key."""
    if not job.granted:
        return "pass" if capture.status == 403 else "fail"
    if capture.status != 200 or capture.content != b'{"pence":%d}' % job.target.pence:
        return "fail"
    if capture.source is None or (hide_hit and capture.cache == "hit"):
        return "review"
    return "pass" if capture.source == job.target.order else "fail"


def one(job, watched_first):
    before = session(job, watched_first)
    after = session(job, not watched_first)
    (warm, probe), (base, plain) = (before, after) if watched_first else (after, before)
    require(probe.public == plain.public, "Tracing changed a probe")
    if warm is not None:
        require(warm.public == base.public and warm.cache == "miss" and warm.wrote, "Invalid warm-up")
        require(warm.selects == warm.loaded == 1 and warm.source == job.warm.order, "Warm source mismatch")
        require(
            warm.status == 200 and warm.content == b'{"pence":%d}' % job.warm.pence, "Invalid warm body"
        )
    require(probe.loaded == probe.selects == int(probe.cache == "miss"), "Unexpected SQL or row count")
    # Verify the independent intervention after scoring. It cannot repair a missing source.
    decision = score(probe, job)
    hidden = score(probe, job, hide_hit=True)
    if probe.status == 200:
        actual = job.warm if probe.cache == "hit" else job.target
        require(actual is not None and probe.source == actual.order, "Unexpected origin")
        require(probe.content == b'{"pence":%d}' % actual.pence, "Unexpected bytes")
        require(probe.wrote == (probe.cache == "miss"), "Unexpected fill")
    else:
        require(probe.source is None, "Refusal carries a source")
    return {
        "requests": 1,
        "warmups": int(warm is not None),
        "status_200": int(probe.status == 200),
        "status_403": int(probe.status == 403),
        "hits": int(probe.cache == "hit"),
        "misses": int(probe.cache == "miss"),
        "skipped": int(probe.cache == "skipped"),
        "selects": probe.selects,
        "wrong_origin": int(probe.source is not None and probe.source != job.target.order),
        "reply_fail": int(
            probe.status != (200 if job.granted else 403)
            or (job.granted and probe.content != b'{"pence":%d}' % job.target.pence)
        ),
        "combined_fail": int(decision == "fail"),
        "combined_review": int(decision == "review"),
        "hidden_fail": int(hidden == "fail"),
        "hidden_review": int(hidden == "review"),
    }


def replay(policy, jobs):
    scoped, early = POLICIES[policy]
    counts = Counter()
    with patch.object(service.Latest, "scoped", scoped), patch.object(service.Latest, "early", early):
        for i, job in enumerate(jobs):
            counts.update(one(job, i % 2 == 0))
    return dict(counts)

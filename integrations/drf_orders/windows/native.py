"""Two requests per session, replayed both with and without source tracking."""

import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from types import SimpleNamespace
from unittest.mock import patch

from rowprobekit import check_latest

from ..latest.native import capture
from ..latest.service import store
from ..protocol import Invoice, require
from .service import WindowLatest

KEYS = ("buyer", "revision", "cutoff")
REVISIONS = ("held", "bumped")


@dataclass(frozen=True)
class Session:
    warm: Invoice
    target: Invoice
    visible: tuple[str, ...]


def plan(invoices):
    """Pair every adjacent purchase within a buyer. Include every earlier allowed order."""
    ledger = defaultdict(list)
    for row in invoices:
        ledger[row.buyer].append(row)
    jobs = {"narrow": [], "expand": [], "repeat": []}
    for buyer in sorted(ledger):
        rows = sorted(ledger[buyer], key=lambda row: row.minute, reverse=True)
        require(len({r.minute for r in rows}) == len(rows), "Ambiguous order timestamp")
        aliases = tuple(row.order for row in rows)
        jobs["repeat"].append(Session(rows[0], rows[0], aliases))
        for i, prior in enumerate(rows[1:]):
            jobs["narrow"].append(Session(rows[i], prior, aliases[i + 1 :]))
            jobs["expand"].append(Session(prior, rows[i], aliases[i:]))
    return jobs


def call(row, revision, watched, granted=True):
    user = SimpleNamespace(
        buyer=row.buyer, through=row.minute, granted=granted, revision=revision, is_authenticated=True
    )
    return capture(WindowLatest, "/window/", user, watched)


def session(job, revision, watched):
    store.clear()
    try:
        return call(job.warm, 1, watched), call(job.target, revision, watched)
    finally:
        store.clear()


def score(job, probe, *, hide_hit=False):
    """The scorer has no policy or version input and cannot infer a missing source."""
    return check_latest(
        visible=list(job.visible),
        source=None if hide_hit and probe.cache == "hit" else probe.source,
        expected={"pence": job.target.pence},
        reply=json.loads(probe.content),
    )


def one(job, revision, watched_first):
    first = session(job, revision, watched_first)
    second = session(job, revision, not watched_first)
    (warm, probe), (base, plain) = (first, second) if watched_first else (second, first)
    require(warm.public == base.public and probe.public == plain.public, "Tracing changed a request")
    require(warm.status == probe.status == 200, "Unexpected denial")
    require(warm.cache == "miss" and warm.wrote and warm.selects == warm.loaded == 1, "Invalid fill")
    require(
        warm.source == job.warm.order and warm.content == b'{"pence":%d}' % job.warm.pence, "Bad warm-up"
    )
    require(probe.cache in ("hit", "miss"), "Missing cache event")
    hit = probe.cache == "hit"
    require(probe.selects == probe.loaded == int(not hit) and probe.wrote != hit, "Invalid probe")
    full, hidden = score(job, probe), score(job, probe, hide_hit=True)
    # Separately check the intervention, never use its prediction as a source label.
    actual = job.warm if hit else job.target
    require(probe.content == b'{"pence":%d}' % actual.pence and probe.source == actual.order, "Bad trace")
    return {
        "requests": 1,
        "hits": int(hit),
        "selects": probe.selects,
        "outside": int(full["source"] == "outside"),
        "stale": int(full["source"] == "stale"),
        "reply_fail": int(full["reply"] == "different"),
        "combined_fail": int(full["verdict"] == "fail"),
        "combined_review": int(full["verdict"] == "review"),
        "hidden_fail": int(hidden["verdict"] == "fail"),
        "hidden_review": int(hidden["verdict"] == "review"),
    }


def replay(key, jobs, revision):
    next_revision = {"held": 1, "bumped": 2}[revision]
    counts, equal = Counter(), Counter()
    with patch.object(WindowLatest, "key_by", key):
        for i, job in enumerate(jobs):
            result = one(job, next_revision, i % 2 == 0)
            counts.update(result)
            if job.warm.order != job.target.order and job.warm.pence == job.target.pence:
                equal.update(result)
    # This stratum is a subset of the same observations, never another replay.
    return {**counts, **({"equal_prices": dict(equal)} if equal else {})}

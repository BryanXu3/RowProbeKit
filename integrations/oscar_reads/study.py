"""Replay the fixed four-step customer service flow. No raw records leave the process."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders.business import COHORTS, Sample, ensure

from .bridge import session
from .endpoint import MODES
from .score import LABELS, judge, worst

ROOT = Path(__file__).parent
PROTOCOL = "79257b6e72f72b2e9c732c1d329fc54cc8c0bd8322ec176c78d1c471a540e8b2"
COUNTS = ("calls", "selects", "rows", "hits", "other", "unknown")
STEPS = ("first", "switch", "blocked", "return")


def contract(sample, group):
    """Requests are ordinary display state. Only the scorer receives the independent bills."""
    cases = []
    for left, right in sample.cohorts[group]:
        a, b = sample.bills[left][0], sample.bills[right][0]
        ensure((a["pence"] == b["pence"]) == (group == "matched"), "Unexpected invoice tie")
        requests = [
            {"buyer": invoice["buyer"], "ticket": invoice["order"], "scope": permission}
            for invoice, permission in ((a, "full"), (b, "full"), (b, "blocked"), (b, "full"))
        ]
        cases.append((requests, (a, b, None, b)))
    return cases


def exercise(shop, known, mode, requests, *, trace):
    """The cache belongs to just one attempt. Blocking does not clear it."""
    runs = []
    for _ in range(2):
        handle = session(mode, shop, known, trace=trace)
        runs.append([handle(request.copy()) for request in requests])
    return list(zip(*runs, strict=True))


def _step(attempts, expected):
    allowed = {expected["order"]} if expected else set()
    delivered = [v for item in attempts for v in item.rows + item.hits]
    return {
        "calls": len(attempts),
        "selects": sum(d.selects for d in attempts),
        "rows": sum(len(d.rows) for d in attempts),
        "hits": sum(len(d.hits) for d in attempts),
        "other": sum(v not in allowed for v in delivered if v is not None),
        "unknown": delivered.count(None),
        "gates": judge(attempts, expected),
    }


def _summarize(steps):
    counts = {key: sum(step[key] for step in steps) for key in COUNTS}
    gates = {key: worst(step["gates"][key] for step in steps) for key in LABELS}
    return {**counts, "gates": gates, "steps": steps}


def compare(shop, known, mode, cases):
    """Require identical redacted patterns for every pair in the displayed group."""
    common = None
    for requests, bills in cases:
        pairs = exercise(shop, known, mode, requests, trace=True)
        steps = [_step(attempts, bill) for attempts, bill in zip(pairs, bills, strict=True)]
        ensure(common is None or common == steps, "Heterogeneous cohort requires separate detail")
        common = steps
    return _summarize(common)


def inventory(sample):
    ensure(sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest() == PROTOCOL, "Changed read protocol")
    return frozenset(row["order"] for row in sample.rows)


def evaluate(sample, shop, *, demo=False):
    known = inventory(sample)
    groups = {}
    totals = Counter()
    for group in ("matched",) if demo else COHORTS:
        cases = contract(sample, group)
        if demo:
            cases = cases[:1]
        modes = {mode: compare(shop, known, mode, cases) for mode in MODES}
        for result in modes.values():
            totals.update({k: len(cases) * result[k] for k in COUNTS})
        groups[group] = {"pairs": len(cases), "per_pair": modes}
    result = {"protocol": PROTOCOL, "groups": groups, "totals": dict(totals)}
    validate(result, sample, demo=demo)
    return result


def _expected(mode, group):
    """Independent accounting by construction, per attempt. No query or row scorer here."""
    out = []
    for position in STEPS:
        blocked = position == "blocked"
        warm = (
            position == "return" and mode in {"split", "mixed"} or position == "switch" and mode == "mixed"
        )
        query = not warm and (not blocked or mode == "late")
        wrong = mode == "mixed" and warm
        excess = (mode == "wide" and query) or (mode == "late" and blocked)
        unknown = mode == "amount" and query
        reply = "fail" if wrong and group != "matched" else "pass"
        db = "fail" if excess or reply == "fail" else "review" if unknown or warm else "pass"
        both = "fail" if excess or wrong else "review" if unknown else "pass"
        out.append(
            {
                "calls": 2,
                "selects": 2 * int(query),
                "rows": 2 * int(query) * (1 + int(mode == "wide")),
                "hits": 2 * int(warm),
                "other": 2 * int(excess or wrong),
                "unknown": 2 * int(unknown),
                "gates": {
                    "reply": reply,
                    "screen": "review" if unknown else reply,
                    "database": db,
                    "combined": both,
                },
            }
        )
    return _summarize(out)


def validate(result, sample=None, *, demo=False):
    sample = sample or Sample()
    inventory(sample)
    expected = {}
    for group in ("matched",) if demo else COHORTS:
        expected[group] = {
            "pairs": 1 if demo else len(contract(sample, group)),
            "per_pair": {mode: _expected(mode, group) for mode in MODES},
        }
    n = sum(row["pairs"] for row in expected.values())
    totals = {k: n * v for k, v in zip(COUNTS, (48, 32, 38, 6, 12, 6), strict=True)}
    reference = {"protocol": PROTOCOL, "groups": expected, "totals": totals}
    ensure(
        json.dumps(result, sort_keys=True) == json.dumps(reference, sort_keys=True),
        "Read evidence does not match the protocol",
    )
    return result

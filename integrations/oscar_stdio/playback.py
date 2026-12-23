"""Only the harness advances the user, authorization and fixture. No tool argument selects an order."""

from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders.business import COHORTS, Sample, ensure
from integrations.oscar_reads.bridge import session
from integrations.oscar_reads.endpoint import MODES
from integrations.oscar_reads.study import contract, inventory
from rowprobekit import observed
from rowprobekit.fetches import project

ROOT = Path(__file__).parent
PROTOCOL = "1cf8341ee45844dba96341e6be68e4780075456302560728916cef996afd05c4"
LENGTHS = {"demo": 48, "matched": 1152, "full": 5376}


@dataclass(slots=True)
class Step:
    group: str
    mode: str
    index: int
    attempt: int
    request: dict
    bill: dict | None


def schedule(sample, scope):
    ensure(scope in LENGTHS, "Unknown transport workload")
    ensure(sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest() == PROTOCOL, "Changed protocol")
    plan = []
    for group in COHORTS if scope == "full" else ("matched",):
        cases = contract(sample, group)
        for mode in MODES:
            for requests, bills in cases[:1] if scope == "demo" else cases:
                for attempt in (1, 2):
                    for index, (request, bill) in enumerate(zip(requests, bills, strict=True)):
                        plan.append(Step(group, mode, index, attempt, request, bill))
    ensure(len(plan) == LENGTHS[scope], "Unexpected schedule length")
    return plan


def redact(item, bill):
    """Only counts and relations go to the temporary evidence stream."""
    allowed = {bill["order"]} if bill else set()
    public = item.reply()
    label = item.response[2]
    if label is None:
        label_state = "missing" if bill else "match"
    else:
        label_state = "match" if label in allowed else "different"
    complete = item.complete and (bool(item.rows) or item.response[0] == "denied")
    joined = item.rows + item.hits
    return public, {
        "selects": item.selects,
        "rows": len(item.rows),
        "hits": len(item.hits),
        "other": sum(entry not in allowed for entry in joined if entry is not None),
        "unknown": joined.count(None),
        "label": label_state,
        "database": project(observed(public, item.rows, complete=complete), allowed),
        "combined": project(observed(public, joined, complete=item.complete), allowed),
    }


class Replay:
    """Thread-bound test shop, reset caches at the beginning of each scripted path."""

    def __init__(self, scope):
        sample = Sample()
        self.plan = schedule(sample, scope)
        self.known = inventory(sample)
        self.shop = sample.open()
        self.rewind()

    def rewind(self):
        self._pos = 0
        self._handle = None

    def next(self, ref):
        if self._pos >= len(self.plan):
            raise ValueError("Workload finished")
        step = self.plan[self._pos]
        if step.index == 0:
            self._handle = session(step.mode, self.shop, self.known)
        item = self._handle(step.request.copy())
        public, detail = redact(item, step.bill)
        self._pos += 1
        return public, {"seq": self._pos, "ref": ref, **detail}

    def close(self):
        from integrations.oscar_mcp.run import _close_shop

        self._handle = None
        _close_shop()

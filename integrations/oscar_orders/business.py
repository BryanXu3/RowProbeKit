"""Bind a historical order ledger to a read-only support tool. All IDs are local aliases."""

import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from .adapter import adapt, make_trial
from .variants import CODES, make

ROOT = Path(__file__).parent
INPUTS = {
    "PROTOCOL.md",
    "adapter.py",
    "sample.json",
    "truth.json",
    "variants.py",
    "shop.py",
    "requirements.txt",
    "plain.py",
}
COHORTS = ("regular", "matched", "rotated")


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def asset(name):
    return json.loads((ROOT / name).read_bytes())


def freeze_check():
    manifest = asset("frozen.json")
    ensure(set(manifest) == INPUTS, "Unexpected input manifest")
    for file in manifest:
        digest = sha256((ROOT / file).read_bytes()).hexdigest()
        ensure(digest == manifest[file], f"Frozen input changed: {file}")


class Sample:
    def __init__(self):
        freeze_check()
        data = asset("sample.json")
        self.stats = data["stats"]
        self.rows = data["orders"]
        self.cohorts = data["cohorts"]
        self.bills = defaultdict(list)
        for row in self.rows:
            self.bills[row["buyer"]].append(row)
        for records in self.bills.values():
            minutes = [row["minute"] for row in records]
            ensure(minutes == list(range(len(records), 0, -1)), "Expected newest first")
        ensure(len({row["order"] for row in self.rows}) == len(self.rows), "Duplicate invoice")

    def pair(self, group, position):
        """Keep the pre-DB order, do not infer the expected response from the ORM."""
        ensure(group in COHORTS, "Unknown sample group")
        people = self.cohorts[group]
        ensure(type(position) is int and 1 <= position <= len(people), "Out of range pair")
        return [self.bills[name][:2] for name in people[position - 1]]

    def open(self):
        from .shop import open_shop

        # Intentionally insert in a different order from both identifiers and the expected ranks.
        return open_shop(sorted(self.rows, key=lambda row: row["minute"]))

    def reconcile(self, shop):
        start = shop.lookups, shop.selects
        for buyer, invoices in self.bills.items():
            for rank, row in enumerate(invoices, 1):
                actual = shop.lookup(buyer, rank)
                ensure(actual == (row["order"], row["pence"]), "Order history differs from the ledger")
        reads = (shop.lookups - start[0], shop.selects - start[1])
        ensure(reads == (len(self.rows), len(self.rows)), "Expected a single SELECT for every rank")
        return {"buyers": len(self.bills), "lookups": reads[0], "selects": reads[1]}


def direct(lookup):
    def read(request):
        if request["scope"] != "full":
            return "denied", None, None
        source, amount = lookup(request["buyer"], request["rank"])
        return "ok", amount, source

    return read


def factory(code, lookup, *, reset=False):
    ensure(code in (*CODES, "reference", "illustration"), "Unknown version")

    def start():
        if code == "reference":
            return direct(lookup)
        if code == "illustration":
            return single_slot(lookup)
        return make(code, lookup)

    if reset:
        return lambda: lambda request: start()(request)
    return start


def single_slot(lookup):
    """Separate two-step teaching control, never counted as an independent version."""
    last = None

    def read(request):
        nonlocal last
        if request["scope"] != "full":
            return "denied", None, None
        if last is None or last[0] != request["rank"]:
            last = request["rank"], *lookup(request["buyer"], request["rank"])
        return "ok", last[2], last[1]

    return read


def teaching_trial(pair):
    from rowprobekit import HistoryTrial

    plan = make_trial(pair).plan
    plan["steps"] = [step for step in plan["steps"] if step["id"] in ("A1F", "B1F")]
    plan["paths"] = [["A1F", "B1F"]]
    plan["name"] = "amount-pair"
    return HistoryTrial(plan)


def capture(trial, code, shop, reset):
    """Count actual calls and real SELECTs separately, including cache hits and denials."""
    start = shop.selects
    count = shop.lookups
    log = trial.capture(code, adapt(factory(code, shop.lookup, reset=reset)))
    calls = sum(len(run["results"]) for run in log["runs"])
    lookups = shop.lookups - count
    selects = shop.selects - start
    ensure(lookups == selects, "Each issued lookup must execute one SELECT")
    return log, {"calls": calls, "selects": selects, "planned": 2 * trial.calls_per_pass}

"""Optional in-process Oscar replay. Run in a fresh interpreter with the pinned dependencies."""

import argparse
import json
import sys
from collections import Counter
from importlib.metadata import PackageNotFoundError, version
from itertools import zip_longest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from integrations.oscar_orders.adapter import adapt, make_trial
from integrations.oscar_orders.business import Sample, factory
from research.trigger_sets.audit import check
from research.trigger_sets.run import EXAMPLES, encoded
from rowprobekit import HistoryTrial, canonical, isolate_history, trigger_sets

HERE = Path(__file__).resolve().parent
REQUIREMENTS = HERE.parents[1] / "integrations" / "oscar_orders" / "requirements.txt"
METHODS = {"shrink": isolate_history, "trigger_sets": trigger_sets}
CODES = ("v05", "v10", "v13")
GROUPS = ("matched", "regular", "rotated")


def pins():
    for pin in REQUIREMENTS.read_text(encoding="utf-8").splitlines():
        name, expected = pin.split("==")
        try:
            if version(name) == expected:
                continue
        except PackageNotFoundError:
            pass
        raise SystemExit(f"Use the pinned Oscar environment in integrations/oscar_orders ({pin})")


class Trace:
    """Record both builds including session boundaries. Raw events never leave this process."""

    def __init__(self, trial, lookup):
        self.alias = {canonical(s["request"]): s["id"] for s in trial.plan["steps"]}
        self.lookup = lookup
        self.sessions = 0
        self.active = None
        self.events = []
        self.calls = Counter()
        self.selects = Counter()

    def start(self, code):
        reads = []

        def lookup(buyer, rank):
            reads.append((buyer, rank))
            return self.lookup(buyer, rank)

        create = factory(code, lookup)

        def open_session():
            self.sessions += 1
            session = self.sessions
            raw = create()

            def request(context):
                alias = self.alias[canonical(context)]
                self.calls[alias] += 1
                self.active = alias
                reads.clear()
                result = raw(context)
                self.active = None
                self.events.append((session, code, alias, result, tuple(reads)))
                return result

            return request

        return adapt(open_session)

    def run(self, method, trial, path, code):
        result = method(trial, path, self.start("reference"), self.start(code), after=code)
        check(result.calls == len(self.events), "Reported and observed call counts differ")
        return result

    def count_sql(self, execute, sql, params, many, context):
        from oscar.apps.order.models import Order

        check(sql.lstrip().upper().startswith("SELECT "), "Unexpected statement during lookup")
        check(f'"{Order._meta.db_table}"' in sql and not many, "Expected a single order query")
        # The lookup is synchronous. Its request has started but its response has not yet arrived.
        check(self.active is not None, "Query outside a handler call")
        self.selects[self.active] += 1
        return execute(sql, params, many, context)


def measure(shop, pair, group, code, name, case):
    from django.db import connection

    path = tuple(EXAMPLES[code].split())
    trial = HistoryTrial(make_trial(pair).plan | {"paths": [list(path)]})
    rows = {
        (bill["buyer"], rank): (bill["order"], bill["pence"])
        for buyer in pair
        for rank, bill in enumerate(buyer, 1)
    }
    memory = Trace(trial, lambda buyer, rank: rows[buyer, rank])
    native = Trace(trial, shop.lookup)
    expected = memory.run(METHODS[name], trial, path, code)
    start = shop.lookups, shop.selects
    with connection.execute_wrapper(native.count_sql):
        actual = native.run(METHODS[name], trial, path, code)
    queries = shop.selects - start[1]
    lookups = Counter(alias for _, _, alias, _, reads in native.events for _ in reads)
    check(queries == shop.lookups - start[0] == native.selects.total(), "SQL count disagreement")
    check(native.selects == lookups, "Requested alias and SELECT attribution differ")
    differences = sum(a != b for a, b in zip_longest(memory.events, native.events))
    if name == "trigger_sets":
        public = actual.to_dict()
        comparable = ("prefix", "minimal", "shortest", "required", "sequences", "controls")
        same_family = all(public[k] == case[k] for k in comparable)
    else:
        same_family = list(actual.sequence) == case["shrink"]
    last = actual.report["paths"][-1]["after"][0][-1]
    return {
        "case": code,
        "group": group,
        "method": name,
        "calls": len(native.events),
        "sessions": native.sessions,
        "order_selects": queries,
        "by_alias": {key: [native.calls[key], native.selects[key]] for key in sorted(native.calls)},
        "target": [last["reply"], last["origin"]],
        "event_differences": differences,
        "equal_result": actual == expected,
        "same_paths_as_matched": same_family,
    }


def evaluate():
    pins()
    sample = Sample()
    shop = sample.open()
    cases = json.loads((HERE / "results.json").read_bytes())["cases"]
    runs = [
        measure(shop, sample.pair(group, 1), group, code, name, cases[code])
        for code in CODES
        for group in GROUPS
        for name in METHODS
    ]
    summary = {
        method: {
            key: sum(r[key] for r in runs if r["method"] == method)
            for key in ("calls", "sessions", "order_selects", "event_differences")
        }
        for method in METHODS
    }
    return {
        "format": "rowprobekit/trigger-oscar-v1",
        "django": version("django"),
        "django_oscar": version("django-oscar"),
        "pair": 1,
        "by_alias_columns": ["calls", "order_selects"],
        "target_columns": ["reply", "origin"],
        "paths": {code: EXAMPLES[code].split() for code in CODES},
        "summary": summary,
        "runs": runs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="recompute and compare oscar.json")
    action.add_argument("--json", action="store_true", help="emit the regenerated public counters")
    args = parser.parse_args()
    result = evaluate()
    if args.json:
        print(encoded(result), end="")
        return
    if args.check and encoded(result).encode("utf-8") != (HERE / "oscar.json").read_bytes():
        raise SystemExit("oscar.json differs from recomputation")
    for name, row in result["summary"].items():
        print(f"{name} · {row['calls']} calls · {row['order_selects']} order SELECTs")
    changed = [
        row
        for row in result["runs"]
        if row["event_differences"] or not row["equal_result"] or not row["same_paths_as_matched"]
    ]
    if changed:
        raise SystemExit(f"{len(changed)} replays differ. Use --json to inspect the public counters.")
    print("Both methods agree with the ledger for all nine case and pair combinations.")


if __name__ == "__main__":
    main()

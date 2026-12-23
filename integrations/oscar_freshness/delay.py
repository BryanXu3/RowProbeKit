"""Replay order-update notifications at deterministic application times."""

import argparse
import hashlib
from collections import Counter
from functools import partial
from pathlib import Path
from time import perf_counter

from rowprobekit import HistoryTrial, canonical, load

from ..oscar_orders.business import ensure, freeze_check
from ..oscar_orders.study import write_new
from .service import ROOT, Timeline, build_handler, rows, windows

OFFSETS = (0, 1, 5, 15)
MODES = {
    "direct": ("direct", None),
    "immediate": ("minutes15", 0),
    "delayed": ("minutes15", 5),
    "absent": ("minutes15", None),
}


def trial_for(position, item):
    prior, latest = rows(position, item)
    calls = [("initial", 0, prior)] + [(f"plus{n}", item[0] + n, latest) for n in OFFSETS]
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "notification",
            "steps": [
                {
                    "id": alias,
                    "request": {"buyer": entry["buyer"], "at": minute},
                    "expect": {"pence": entry["pence"]},
                    "sources": [entry["order"]],
                }
                for alias, minute, entry in calls
            ],
            "paths": [[step[0] for step in calls]],
        }
    )


def measure(entries, timeline, verbose=False):
    totals = {}
    for name in MODES:
        totals[name] = {"observed": {str(n): Counter() for n in OFFSETS}, "calls": 0, "selects": 0}
    digest = hashlib.sha256()
    for i, item in enumerate(entries, 1):
        gap, prior, latest = item
        trial = trial_for(i, item)
        reference = None
        for name, (policy, notice) in MODES.items():
            before = timeline.selects
            log = trial.capture(name, partial(build_handler, policy, timeline, notice=notice))
            digest.update(canonical(log))
            actual = timeline.selects - before
            if name == "direct":
                reference = log
                log = {**log, "build": "direct-again"}
            report = trial.assess(reference, log)
            after = report["summary"]["after"]
            ensure(after["calls"] == 20 and after["cold"]["pass"] == 5, "Incorrect single step")
            ensure(report["summary"]["before"]["all"]["pass"] == 6, "Check the reference")
            end = totals[name]
            end["calls"] += after["calls"]
            end["selects"] += actual
            trace = report["paths"][-1]["after"]
            ensure(
                trace[0] == trace[1] and trace[0][0] == {"origin": "match", "reply": "match"},
                "Non-repeatable",
            )
            for offset, actual_cell in zip(OFFSETS, trace[0][1:], strict=True):
                stale = actual_cell["origin"] == "different"
                mismatch = actual_cell["reply"] == "different"
                target = (
                    name in ("absent", "delayed") and (name == "absent" or offset < 5) and gap + offset < 15
                )
                ensure(stale == target and not (mismatch and not stale), "Review visibility vs notice")
                ensure(mismatch == (stale and prior != latest), "Wrong amount")
                ensure(
                    actual_cell["reply"] in ("match", "different")
                    and actual_cell["origin"] in ("match", "different"),
                    "Evidence unavailable",
                )
                end["observed"][str(offset)].update(
                    orders=int(stale), amounts=int(mismatch), hidden=int(stale and not mismatch)
                )
        if verbose and i % 500 == 0:
            print("Replayed", i, flush=True)
    for data in totals.values():
        data["observed"] = {key: dict(val) for key, val in data["observed"].items()}
    return {"accounts": len(entries), "policies": totals, "digest": digest.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--write", type=Path)
    output.add_argument("--check", action="store_true")
    args = parser.parse_args()
    freeze_check()
    entries = windows()
    started = perf_counter()
    data = measure(entries, Timeline(entries), True)
    data["protocol"] = hashlib.sha256((ROOT / "DELAY.md").read_bytes()).hexdigest()
    print(data["policies"])
    print(f"Fresh process setup and replay {perf_counter() - started:.3f} s")
    if args.check:
        ensure(canonical(load(ROOT / "delay.json")) == canonical(data), "Notification replay changed")
    else:
        write_new(args.write, data)


if __name__ == "__main__":
    main()

"""Re-run the held-out time windows through the actual query and cache implementations."""

import argparse
import hashlib
from collections import Counter
from functools import partial
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from rowprobekit import canonical, load

from ..oscar_orders.business import ensure, freeze_check
from ..oscar_orders.study import write_new
from .service import PATHS, POLICIES, ROOT, Timeline, build_handler, make_trial, windows

# This specification remains independent of the service's cache implementation.
LIFETIMES = {
    "direct": 0,
    "unlimited": None,
    "minutes15": 15,
    "hour": 60,
    "day": 1440,
    "week": 10080,
    "refresh": 10080,
}


def predict(policy, path, item):
    gap, old, new = item
    elapsed = gap if path == "invoices" else 1
    ttl = LIFETIMES[policy]
    hit = (
        policy != "direct"
        if path == "unchanged"
        else (policy != "refresh" and (ttl is None or elapsed < ttl))
    )
    stale = path != "unchanged" and hit
    return hit, stale, stale and old != new


def check_reports(position, item, policy, trial, control, candidate, select_count):
    full = trial.assess(control, candidate)
    visible = trial.assess(control, candidate, outputs_only=True)
    ensure(full["summary"]["after"]["cold"]["pass"] == 3, "Single read changed")
    ensure(full["summary"]["before"]["all"]["pass"] == 6, "Reference could not be verified")
    ensure(full["summary"]["after"]["calls"] == 18, "Incomplete read")
    hits = 0
    measurements = {}
    for i, (name, path) in enumerate(PATHS.items(), 3):
        hit, expected, amount_wrong = predict(policy, name, item)
        traced = full["paths"][i]
        reply = visible["paths"][i]
        ensure(traced["path"] == path == reply["path"], "Unexpected schedule")
        if hit:
            hits += 2
        ensure(traced["gate"] == ("fail" if expected else "pass"), "Unexpected invoice")
        ensure(reply["gate"] == ("fail" if amount_wrong else "pass"), "Unexpected amount")
        for attempt in traced["after"]:
            ensure(attempt[0] == {"origin": "match", "reply": "match"}, "Unexpected first read")
            ensure(
                attempt[1]
                == {
                    "origin": "different" if expected else "match",
                    "reply": "different" if amount_wrong else "match",
                },
                "Unexpected repeat",
            )
        # Keep the recorded verdicts. The independent formula above only checks consistency.
        measurements[name] = (traced["gate"] == "fail", reply["gate"] == "fail")
    ensure(18 - hits == select_count, f"Unexpected actual SELECT count at position {position}")
    return measurements


def evaluate(entries, timeline, *, verbose=False):
    hashes = {policy: hashlib.sha256() for policy in POLICIES}
    costs = {policy: Counter() for policy in POLICIES}
    observations = {k: {name: Counter() for name in PATHS} for k in POLICIES}
    seen = hashlib.sha256()
    for position, item in enumerate(entries, 1):
        trial = make_trial(position, item)
        control = None
        for policy in POLICIES:
            initial = timeline.selects
            log = trial.capture(policy, partial(build_handler, policy, timeline))
            selects = timeline.selects - initial
            hashes[policy].update(canonical(log))
            if policy == "direct":
                control = log
                # HistoryTrial requires different identifiers. Reuse the one direct capture.
                probe = {**log, "build": "direct_recheck"}
            else:
                probe = log
            counts = check_reports(position, item, policy, trial, control, probe, selects)
            costs[policy].update(calls=sum(len(r["results"]) for r in log["runs"]), selects=selects)
            for name, (wrong_order, wrong_amount) in counts.items():
                row = observations[policy][name]
                row.update(
                    orders=int(wrong_order),
                    amounts=int(wrong_amount),
                    hidden=int(wrong_order and not wrong_amount),
                    ok=int(not wrong_order),
                )
                seen.update(canonical([position, policy, name, wrong_order, wrong_amount]))
        if verbose and position % 500 == 0:
            print("Processed", position, flush=True)
    return {
        "accounts": len(entries),
        "orders": len(entries) * 2,
        "policies": {
            name: {key: dict(row) for key, row in items.items()} for name, items in observations.items()
        },
        "costs": {key: dict(value) for key, value in costs.items()},
        "same_amount": sum(old == new for _, old, new in entries),
        "overlap_at_one_minute": sum(gap == 1 for gap, _, _ in entries),
        "capture_digest": {k: h.hexdigest() for k, h in hashes.items()},
        "decisions": seen.hexdigest(),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--write", type=Path)
    out.add_argument("--check", action="store_true")
    parser.add_argument("--timing", type=Path)
    args = parser.parse_args()
    freeze_check()
    ensure(version("cachetools") == "8.0.5", "Use the pinned cachetools version")
    entries = windows()
    started = perf_counter()
    timeline = Timeline(entries)
    replay = perf_counter()
    result = evaluate(entries, timeline, verbose=True)
    elapsed = perf_counter() - replay
    result["windows_sha256"] = hashlib.sha256((ROOT / "windows.json").read_bytes()).hexdigest()
    result["versions"] = {name: version(name) for name in ("django-oscar", "Django", "cachetools")}
    if args.check:
        ensure(canonical(result) == canonical(load(ROOT / "results.json")), "Timeline result changed")
    else:
        write_new(args.write, result)
    for name, item in result["policies"].items():
        print(name, dict(item["invoices"]), dict(result["costs"][name]))
    print(f"Replayed {len(entries)} windows in {elapsed:.3f} s")
    if args.timing:
        write_new(args.timing, {"startup": round(replay - started, 5), "elapsed": round(elapsed, 5)})


if __name__ == "__main__":
    main()

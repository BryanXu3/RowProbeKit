"""Can a larger total budget retain all the earlier failing versions and paths?"""

import argparse
from collections import Counter
from pathlib import Path

from rowprobekit import HistoryTrial, canonical, extend_schedule

from .business import Sample, asset, ensure
from .permutations import ORDERS, evaluate, scheduled
from .study import write_new


def replay():
    truth = asset("truth.json")
    pair = Sample().pair("regular", 1)
    rows = []
    for index in ORDERS:
        trial = scheduled(pair, 22, index)
        first = evaluate(trial, pair, truth)[0]
        row = {}
        for n in (44, 88):
            extended = HistoryTrial(extend_schedule(trial.plan, budget=n))
            ensure(extended.paths[: len(trial.paths)] == trial.paths, "Lost earlier path")
            summary = evaluate(extended, pair, truth)[0]
            ensure(set(first["found"]) <= set(summary["found"]), "Lost earlier finding")
            ensure(not summary["flagged_good"], "Normal version flagged")
            row[str(n)] = {
                "found": summary["found"],
                "prior": first["found"],
                "calls": extended.calls_per_pass,
                "gaps": summary["gaps_found"],
            }
            trial, first = extended, summary
        rows.append(row)
    result = {}
    for budget in ("44", "88"):
        records = [row[budget] for row in rows]
        result[budget] = {
            "found": dict(Counter(str(len(r["found"])) for r in records)),
            "total": sum(len(r["found"]) for r in records),
            "calls": dict(Counter(str(r["calls"]) for r in records)),
            "losses": sum(bool(set(r["prior"]) - set(r["found"])) for r in records),
            "reviewed_both": sum(len(r["gaps"]) == 2 for r in records),
        }
    return {"sample": "regular-1", "orders": len(ORDERS), "summary": result, "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--check", action="store_true")
    out.add_argument("--write", type=Path)
    args = parser.parse_args()
    result = replay()
    if args.check:
        ensure(canonical(result) == canonical(asset("retention.json")), "Preservation run changed")
    else:
        write_new(args.write, result)
    print(result["summary"])


if __name__ == "__main__":
    main()

"""Minimum number of unsafe positions under a call cap, conditional on full nominal diagnosis.

This sensitivity analysis has a different tie rule from the original 15-call experiment.
"""

import argparse
import json
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parent / "minimum_replay"), str(ROOT / "src"), str(ROOT)]


def signature_profile(columns):
    """Keep the partition of single-witness pairs by witness position."""
    once, groups = 0, {}
    for index, (left, right) in enumerate(combinations(columns, 2)):
        different = left ^ right
        if different:
            once |= 1 << index
            if different.bit_count() == 1:
                groups[different] = groups.get(different, 0) | (1 << index)
    return once, tuple(sorted(groups.values()))


def union(left, right):
    """Only a singleton absent on the entire opposite side remains a singleton."""
    u, unique_u = left
    v, unique_v = right
    a = [x & ~v for x in unique_u if x & ~v]
    b = [x & ~u for x in unique_v if x & ~u]
    return u | v, tuple(sorted(a + b))


def build(raw):
    from research.missing_verdict.audit import PENDING, WORDS

    earliest, tied = {}, Counter()
    for k in range(2, 9):
        for word in product(WORDS, repeat=k):
            values = [0, *(int(sig, 2) for sig in raw.run(word, PENDING))]
            key = signature_profile(values)
            earliest.setdefault(key, word)
            if k == 7 and key[0].bit_count() == 28:
                tied[str(len(key[1]))] += 4 ** word.count("A1D")
    return earliest, tied


def minimize(rows, target, cap):
    """Enumerate profile multisets at shortest representative costs, allowing paid repeats."""
    ordered = sorted((len(path), path, key) for key, path in rows.items() if key[0])
    best = {}

    def visit(start, cost, state, chosen):
        if state[0] == target:
            rank = (len(state[1]), cost, len(chosen), chosen)
            if cost not in best or rank < best[cost]:
                best[cost] = rank
        for i in range(start, len(ordered)):
            price, path, offer = ordered[i]
            fee = cost + price
            if fee > cap:
                break
            if fee + 2 > cap and state[0] | offer[0] != target:
                continue
            visit(i, fee, union(state, offer), chosen + ((price, path),))

    visit(0, 0, (0, ()), ())
    return {b: min(row for cost, row in best.items() if cost <= b) for b in range(min(best), cap + 1)}


def recompute():
    from erase import FORMAT, evaluate, require
    from measure import COLD, Ledger, capture, direct_erasure_check, setup, trial_for

    from integrations.oscar_orders.variants import CODES
    from research.missing_verdict.audit import PENDING, Raw

    raw = Raw()
    earliest, tied = build(raw)
    target = (1 << (len(PENDING) * (len(PENDING) + 1) // 2)) - 1
    minima = minimize(earliest, target, 12)
    sample, roles, _ = setup()
    pair = sample.pair("matched", 1)
    ledger = Ledger(pair)
    rows, verified = [], {}
    for cap, (unsafe, cost, _, selected) in minima.items():
        optional = tuple(p for _, p in selected)
        require(len(set(optional)) == len(optional), "Need a distinct native realization of a repeated row")
        if optional not in verified:
            trial = trial_for(pair, optional)
            table, _, _ = capture(pair, trial, ledger.lookup)
            signatures = {c: "".join(table[p][c] for p in trial.paths) for c in CODES}
            data = {
                "format": FORMAT,
                **roles,
                "paths": list(map(list, trial.paths)),
                "signatures": signatures,
            }
            report = {"paths": data["paths"], "signatures": signatures, **evaluate(data)}
            direct_erasure_check(report, roles["faults"])
            require(report["baseline"]["safe"], "Incomplete nominal diagnostic coverage")
            verified[optional] = report
        actual = verified[optional]
        summary = actual["summary"]
        require(
            summary["calls"] == len(COLD) + cost and len(summary["unsafe_positions"]) == unsafe,
            "Native erasures differ from the profile calculation",
        )
        rows.append(
            {
                "budget": len(COLD) + cap,
                "calls": summary["calls"],
                "unsafe_count": unsafe,
                "unsafe_positions": summary["unsafe_positions"],
                "safe_positions": summary["safe_positions"],
                "paths": actual["paths"],
                "signatures": actual["signatures"],
            }
        )
    return {
        "profile_classes": len(earliest),
        "single_seven_call_nominal_suites_by_unsafe_count": tied,
        "distinct_native_replays": len(verified),
        "frontier": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="emit the recomputed sensitivity analysis")
    args = parser.parse_args()
    report = recompute()
    encoded = json.dumps(report, indent=2, sort_keys=True) + "\n"
    if args.json:
        print(encoded, end="")
        return
    if encoded.encode("utf-8") != (HERE / "frontier.json").read_bytes():
        raise SystemExit("Sensitivity results differ")
    for row in report["frontier"]:
        print(f"Cap {row['budget']}, used {row['calls']}, unsafe positions {row['unsafe_positions']}")


if __name__ == "__main__":
    main()

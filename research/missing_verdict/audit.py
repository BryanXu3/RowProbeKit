"""Check the lower bound using four original handlers, without importing the optimizer or library.

The exact-cost census then examines only sessions that saturate the independent bound.
"""

import argparse
import json
from collections import Counter
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from itertools import combinations, combinations_with_replacement, product
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / "integrations" / "oscar_orders"
COLD = tuple((s,) for s in "A1F A1D A2F A2D B1F B1D B2F B2D".split())
WORDS = ("A1D", "A1F", "A2F", "B1F", "B2F")
FOUR = ("v05", "v06", "v10", "v14")
PENDING = ("v01", "v05", "v06", "v08", "v10", "v13", "v14")


def check(test, message):
    if not test:
        raise ValueError(message)


def fields(items):
    check(len(dict(items)) == len(items), "Duplicate field")
    return dict(items)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=fields)


def same(a, b, name):
    check(json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True), f"Changed {name}")


class Raw:
    def __init__(self):
        lock = SOURCE / "frozen.json"
        digest = "a091f2c7970ebfea2eff44ce0f2ea0b0d26aea6051a5b03066cf53c6c9c382a0"
        check(sha256(lock.read_bytes()).hexdigest() == digest, "Invalid lock")
        for name, expected in read(lock).items():
            check(sha256((SOURCE / name).read_bytes()).hexdigest() == expected, f"Changed input {name}")
        spec = spec_from_file_location("missing_verdict_order_fixtures", SOURCE / "variants.py")
        check(spec is not None and spec.loader is not None, "Missing pinned fixture source")
        fixture = module_from_spec(spec)
        spec.loader.exec_module(fixture)
        self.make = fixture.make
        sample = read(SOURCE / "sample.json")
        truth = read(SOURCE / "truth.json")
        self.faults = [c for c in sorted(truth) if truth[c]["kind"] == "fail"]
        self.codes = sorted(truth)
        buyers = dict(zip("AB", sample["cohorts"]["matched"][0], strict=True))
        self.rows = {}
        for buyer in buyers.values():
            invoices = [r for r in sample["orders"] if r["buyer"] == buyer]
            self.rows[buyer] = sorted(invoices, key=lambda row: row["minute"], reverse=True)
        self.calls = {}
        for (alias,) in COLD:
            buyer, rank = buyers[alias[0]], int(alias[1])
            allowed = alias[2] == "F"
            order, amount = self.lookup(buyer, rank)
            self.calls[alias] = (
                {"buyer": buyer, "rank": rank, "scope": "full" if allowed else "blocked"},
                ("ok", amount, order) if allowed else ("denied", None, None),
            )

    def lookup(self, buyer, rank):
        invoice = self.rows[buyer][rank - 1]
        return invoice["order"], invoice["pence"]

    def run(self, path, codes):
        requests = [self.calls[letter] for letter in path]
        result = []
        for code in codes:
            handler = self.make(code, self.lookup)
            events = []
            for request, target in requests:
                value = handler(request)
                if value == target:
                    events.append("0")
                elif value[0] == "ok" and value[:2] == target[:2] and value[2] is None:
                    events.append("?")
                else:
                    events.append("1")
            result.append("".join(events))
        return tuple(result)


def build_bound(raw):
    """Directly count failures on four faults. Capture complete columns only for tight words."""
    maxima, tight = [], {}
    for length in range(1, 9):
        limit = max(0, length - 2)
        best, witness, scores = -1, None, Counter()
        tight[length] = []
        for path in product(WORDS, repeat=length):
            alternate = tuple(
                ("A2D", "B2D", "B1D")[j % 3] if step == "A1D" else step for j, step in enumerate(path)
            )
            cells = raw.run(alternate, FOUR)
            tally = [min(2, column.count("1")) for column in cells]
            total = sum(tally)
            copies = 4 ** sum(s.endswith("D") for s in path)
            scores[str(total)] += copies
            check(total <= limit, f"Invalid four-fault upper bound on {path}")
            if total > best:
                best, witness = total, {"word": path, "clipped": tally}
            if length >= 4 and total == limit:
                columns = raw.run(path, PENDING)
                check(tuple(columns[PENDING.index(c)] for c in FOUR) == cells, "Denial substitution failed")
                tight[length].append((path, copies, columns))
        check(sum(scores.values()) == 8**length and best == limit, "Wrong path population or maximum")
        maxima.append({"length": length, "maximum": best, "example": witness, "raw_score_counts": scores})
    return maxima, tight


def judge(columns):
    """Compare complete strings after literally deleting each possible position."""
    detected = all(x.count("1") >= 2 for x in columns)
    if not detected:
        return False, False
    for i in range(len(columns[0])):
        survivors = {x[:i] + x[i + 1 :] for x in columns}
        if len(survivors) < len(columns):
            return True, False
    return True, True


def tight_census(tight, retained):
    """Every optimum has two tight sessions. Enumerate their raw alias classes directly."""
    shapes, first = [], {}
    for a, b in ((4, 8), (5, 7), (6, 6)):
        candidates = combinations_with_replacement(tight[a], 2) if a == b else product(tight[a], tight[b])
        detected = separated = 0
        for (p, cp, xp), (q, cq, xq) in candidates:
            copies = comb(cp, 2) if p == q else cp * cq
            if not copies:
                continue
            signatures = tuple(x + y for x, y in zip(xp, xq, strict=True))
            hits, ok = judge(signatures)
            detected += copies * hits
            separated += copies * ok
            if ok:
                check(p != q, "Repeated alias class requires explicit witness expansion")
                first.setdefault((a, b), (p, q))
        shapes.append(
            {
                "lengths": [a, b],
                "raw_suites": comb(8**a, 2) if a == b else 8 ** (a + b),
                "detect_all": detected,
                "diagnose_all": separated,
            }
        )
    extensions = 0
    earliest = None
    for path, copies, columns in tight[6]:
        if judge(tuple(a + b for a, b in zip(retained, columns, strict=True)))[1]:
            extensions += copies
            earliest = earliest or path
    check(earliest is not None and len(first) == 3, "Expected feasible optima at all lengths")
    return (
        {"replanned": shapes, "retained": {"length": 6, "raw_additions": 8**6, "diagnose_all": extensions}},
        first,
        earliest,
    )


def check_plan(raw, plan):
    paths = tuple(map(tuple, plan["paths"]))
    check(paths[:8] == COLD and len(set(paths)) == len(paths), "Invalid resets")
    check(all(2 <= len(p) <= 8 for p in paths[8:]), "Wrong session length")
    parts = [raw.run(p, raw.codes) for p in paths]
    signatures = {c: "".join(part[i] for part in parts) for i, c in enumerate(raw.codes)}
    same(signatures, plan["signatures"], "plan replay")
    scores = [sum(min(2, row[raw.codes.index(c)].count("1")) for c in FOUR) for row in parts[8:]]
    same(scores, plan["four_scores"], "per-session score")
    erasures = []
    for session, path in enumerate(paths, 1):
        for step, request in enumerate(path, 1):
            i = len(erasures)
            shorter = {c: signatures[c][:i] + signatures[c][i + 1 :] for c in raw.faults}
            missed = [c for c, sig in shorter.items() if "1" not in sig]
            ties = [[a, b] for a, b in combinations(raw.faults, 2) if shorter[a] == shorter[b]]
            erasures.append(
                {
                    "position": i + 1,
                    "session": session,
                    "step": step,
                    "request": request,
                    "missed": missed,
                    "unresolved": ties,
                    "detected": 9 - len(missed),
                    "separated": 36 - len(ties),
                    "safe": not missed and not ties,
                }
            )
    same(erasures, plan["erasures"], "position-by-position erasures")
    unsafe = [e["position"] for e in erasures if not e["safe"]]
    same(unsafe, plan["summary"]["unsafe_positions"], "unsafe positions")
    return {"calls": len(erasures), "safe": len(erasures) - len(unsafe)}


def audit():
    raw = Raw()
    cold = [raw.run(p, raw.faults) for p in COLD]
    zeros = "0" * len(COLD)
    initial = dict(zip(raw.faults, map("".join, zip(*cold, strict=True)), strict=True))
    same([c for c, sig in initial.items() if sig == zeros], PENDING, "cold equivalence class")
    for a, b in combinations([*initial.values(), zeros], 2):
        check((a == b == zeros) or sum(x != y for x, y in zip(a, b, strict=True)) >= 2, "Cold ambiguity")

    # Obtain the mandatory extension prefix from the original archive, before seeing the new result.
    prior = HERE.parent / "minimum_replay" / "results.json"
    check(
        sha256(prior.read_bytes()).hexdigest()
        == "665ae4cb2d2fcee15579ac82ba0e41939138608b30f2cbaaaa1df25e637d9602",
        "Changed nominal input",
    )
    path = tuple(read(prior)["plans"]["step"]["paths"][-1])
    check(
        len(path) == 7 and all(col.count("1") == 1 for col in raw.run(path, FOUR)), "Wrong retained score"
    )
    maxima, tight = build_bound(raw)
    counts, first, extension = tight_census(tight, raw.run(path, PENDING))
    target = 2 * len(FOUR)
    minimum_sessions = (target + maxima[-1]["maximum"] - 1) // maxima[-1]["maximum"]
    lower = len(COLD) + target + 2 * minimum_sessions
    retained_lower = len(COLD) + len(path) + target - len(FOUR) + 2

    result_file = HERE / "results.json"
    results = read(result_file)
    same(results["four"], FOUR, "four witnesses")
    same(results["uniform"], counts, "raw census")
    for recorded, new in zip(results["population"]["by_length"], maxima, strict=True):
        same(recorded["four_counts"], new["raw_score_counts"], "score histogram")
        same(recorded["maximum_four_score"], new["maximum"], "score maximum")
    plans = results["plans"]
    expected = {
        "nominal": (path,),
        "lexicographic": first[4, 8],
        "robust": first[6, 6],
        "extension": (path, extension),
    }
    for name, additional in expected.items():
        same(plans[name]["paths"], COLD + additional, f"{name} paths")
    same(plans["repeat"]["paths"], COLD + (path, (path[0], "A2D", *path[2:])), "repeat design")
    chosen = plans["robust"]["paths"]
    other = plans["neighbor"]["paths"]
    same(chosen[:-1], other[:-1], "unchanged neighbor prefix")
    changed = [(i, a, b) for i, (a, b) in enumerate(zip(chosen[-1], other[-1], strict=True), 1) if a != b]
    same(changed, [(3, "A1F", "B2F")], "matched substitution")

    def separated_pairs(last):
        names = ("all-pass", *PENDING)
        words = ("0" * len(last), *raw.run(last, PENDING))
        return [(names[a], names[b]) for a, b in combinations(range(len(names)), 2) if words[a] != words[b]]

    same(separated_pairs(chosen[-1]), separated_pairs(other[-1]), "nominal neighbor partition")
    costs = {name: check_plan(raw, plan) for name, plan in plans.items()}
    for name, cost in (("robust", lower), ("lexicographic", lower), ("extension", retained_lower)):
        same(costs[name], {"calls": cost, "safe": cost}, f"{name} optimum")
    return {
        "results_sha256": sha256(result_file.read_bytes()).hexdigest(),
        "core": FOUR,
        "maxima": maxima,
        "minimum_extra_sessions": minimum_sessions,
        "minimum_calls": lower,
        "minimum_calls_retaining_nominal": retained_lower,
        "optimum_raw_suites": sum(row["diagnose_all"] for row in counts["replanned"]),
        "optimum_raw_extensions": counts["retained"]["diagnose_all"],
        "checks": costs,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="emit a new certificate to stdout")
    args = parser.parse_args()
    certificate = audit()
    if args.json:
        print(json.dumps(certificate, indent=2, sort_keys=True))
        return
    same(certificate, read(HERE / "certificate.json"), "certificate")
    print("Verified the four-fault bound and each erased position without using the solver.")
    print(f"{certificate['minimum_calls']} calls, {certificate['optimum_raw_suites']:,} minimum suites.")
    print(
        f"{certificate['minimum_calls_retaining_nominal']} calls if retained, "
        f"{certificate['optimum_raw_extensions']} minimum additions."
    )


if __name__ == "__main__":
    main()

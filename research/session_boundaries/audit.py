"""Rebuild results.json from the order sample, labels and frozen session handlers."""

import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, pairwise, product
from pathlib import Path

HERE = Path(__file__).resolve().parent
INPUTS = HERE.parents[1] / "integrations" / "oscar_orders"

MENU = "A1F A1D A2F A2D B1F B1D B2F B2D".split()
COLD = tuple((step,) for step in MENU)
ISOLATED = tuple(product(MENU, repeat=2))
SEEDS = range(8)
STATES = ("pass", "review", "fail")


def require(condition, message):
    if not condition:
        raise SystemExit(f"Audit failed: {message}")


def rotations(seed):
    """Consume each edge once, then take modular slices of the reversed postorder."""
    outgoing = {
        a: iter(sorted(MENU, key=lambda b: sha256(f"{seed}:{a}:{b}".encode()).digest())) for a in MENU
    }
    circuit = []

    def visit(step):
        for target in outgoing[step]:
            visit(target)
        circuit.append(step)

    visit("A1F")
    circuit.reverse()
    require(len(circuit) == 65 and circuit[0] == circuit[-1] == "A1F", "invalid Euler circuit")
    cuts = (0, 7, 14, 21, 28, 34, 40, 46, 52, 58, 64)
    for start in range(64):
        yield tuple(
            tuple(circuit[(start + i) % 64] for i in range(lo, hi + 1)) for lo, hi in pairwise(cuts)
        )


def invariants(suite):
    require(len(suite) == 10 and max(map(len, suite)) == 8, "invalid session bounds")
    require(sum(map(len, COLD + suite)) == 82, "invalid call budget")
    require(sorted(edge for path in suite for edge in pairwise(path)) == sorted(ISOLATED), "edge counts")
    masks = ["".join(step[2] for step in path) for path in suite]
    depths = [sorted(path[i] for path in suite if i < len(path)) for i in range(8)]
    return masks, depths, sorted(path[-1] for path in suite)


def neighbours(suite):
    # Bucket by split, shared call and tail permissions. Mask length enforces equal lengths.
    joins = defaultdict(list)
    for i, path in enumerate(suite):
        for k in range(1, len(path) - 1):
            joins[k, path[k], tuple(step[2] for step in path[k + 1 :])].append(i)
    candidates = [(i, j, k) for (k, _, _), indices in joins.items() for i, j in combinations(indices, 2)]
    baseline = invariants(suite)
    seen = {tuple(sorted(suite))}
    for i, j, k in sorted(candidates):
        a, b = suite[i], suite[j]
        if a[:k] == b[:k] or a[k + 1 :] == b[k + 1 :]:
            continue
        child = list(suite)
        child[i], child[j] = a[:k] + b[k:], b[:k] + a[k:]
        key = tuple(sorted(child))
        if key not in seen:
            seen.add(key)
            require(invariants(tuple(child)) == baseline, "swap changed a fixed property")
            yield (i, j, k), tuple(child)


def ledger(sample, group):
    from variants import make

    buyers = dict(zip("AB", sample["cohorts"][group][0], strict=True))
    ranked = {}
    for buyer in buyers.values():
        rows = (row for row in sample["orders"] if row["buyer"] == buyer)
        ranked[buyer] = sorted(rows, key=lambda row: -row["minute"])

    def lookup(buyer, rank):
        row = ranked[buyer][rank - 1]
        return row["order"], row["pence"]

    requests, expected = {}, {}
    for step in MENU:
        buyer, rank, allowed = buyers[step[0]], int(step[1]), step[2] == "F"
        requests[step] = {"buyer": buyer, "rank": rank, "scope": "full" if allowed else "blocked"}
        order, amount = lookup(buyer, rank)
        expected[step] = ("ok", amount, order) if allowed else ("denied", None, None)

    def capture(code, path):
        def run():
            handle = make(code, lookup)
            return tuple(handle(requests[step].copy()) for step in path)

        replies = run()
        require(replies == run(), f"unstable session {group} {code} {path}")
        return replies

    return expected, capture


def grade(expected, path, replies):
    severity = 0
    for step, reply in zip(path, replies, strict=True):
        if reply == expected[step]:
            continue
        if reply[0] == "ok" and reply[:2] == expected[step][:2] and reply[2] is None:
            severity = 1
        else:
            return 2
    return severity


def evaluate(sample, group, labels, suites, paths):
    expected, capture = ledger(sample, group)
    events, grades = {}, {}
    for code, path in product(labels, paths):
        replies = capture(code, path)
        events[code, path] = replies
        grades[code, path] = grade(expected, path, replies)

    controls = {}
    for code, kind in labels.items():
        observed = {grades[code, path] for path in paths}
        expected_grade = STATES.index(kind)
        require(observed == {0, expected_grade}, f"unexpected path verdicts for {code}")
        if kind != "fail":
            controls[code] = [STATES[i] for i in sorted(observed)]

    def judge(suite):
        return {code: STATES[max(grades[code, path] for path in COLD + suite)] for code in labels}

    def replay(suite, indices, changed):
        # Fresh sessions for the entire arm, including controls and unmodified paths.
        trace = {code: [] for code in changed}
        for code, path in product(labels, COLD + suite):
            replies = capture(code, path)
            require(replies == events[code, path], f"replay mismatch {code} {path}")
            if code in trace and path in (suite[indices[0]], suite[indices[1]]):
                trace[code].append(
                    [
                        {"expected": expected[step][2], "actual": reply[2]}
                        for step, reply in zip(path, replies, strict=True)
                    ]
                )
        return {"suite": suite, "trace": trace, "verdicts": judge(suite)}

    return [judge(suite) for suite in suites], controls, replay


def summarize(labels, parents, swaps, verdicts, controls, replay):
    isolated, *rest = verdicts
    detected = [{code for code, state in row.items() if state == "fail"} for row in rest]
    packed = dict(zip(parents, detected[: len(parents)], strict=True))
    changes, directions, affected = Counter(), Counter(), set()
    strata = [{"swaps": 0, "changed": 0} for _ in SEEDS]
    witnesses = {}
    for (key, (i, j, k), child), after in zip(swaps, detected[len(parents) :], strict=True):
        seed, rotation = key
        strata[seed]["swaps"] += 1
        before = packed[key]
        changed = sorted(before ^ after)
        if not changed:
            continue
        changes.update(changed)
        affected.add(key)
        strata[seed]["changed"] += 1
        delta = len(after) - len(before)
        directions["more" if delta > 0 else "fewer" if delta < 0 else "same"] += 1
        for name in ("example", "equal_count"):
            if not replay or name in witnesses or (name == "equal_count" and delta):
                continue
            witnesses[name] = {
                "seed": seed,
                "rotation": rotation,
                "joint": k,
                "paths": [i, j],
                "version": changed[0],
                "arms": [replay(suite, (i, j), changed) for suite in (parents[key], child)],
            }

    faults = {}
    for code, kind in labels.items():
        if kind == "fail":
            counts = [sum(code in packed[seed, r] for r in range(64)) for seed in SEEDS]
            faults[code] = {
                "by_seed": counts,
                "packed_detections": sum(counts),
                "swaps_changing_verdict": changes[code],
            }
    return {
        "control_path_verdicts": controls,
        "isolated": isolated,
        "packed_fault_counts": Counter(str(len(row)) for row in packed.values()),
        "faults": faults,
        "parents": {"eligible": len({key for key, _, _ in swaps}), "affected": len(affected)},
        "swaps_by_seed": strata,
        "swaps_changing_any_fault": sum(directions.values()),
        "swap_directions": directions,
    }, witnesses


def unique_fields(items):
    fields = dict(items)
    require(len(fields) == len(items), "duplicate key in results.json")
    return fields


def compare(fresh, saved, path="results.json"):
    """Stop at the first differing field, including JSON type changes."""
    require(type(fresh) is type(saved), f"{path}: wrong type")
    if isinstance(fresh, dict):
        require(fresh.keys() == saved.keys(), f"{path}: missing or extra field")
        for key in fresh:
            compare(fresh[key], saved[key], f"{path}.{key}")
    elif isinstance(fresh, list):
        require(len(fresh) == len(saved), f"{path}: wrong length")
        for i, (a, b) in enumerate(zip(fresh, saved, strict=True)):
            compare(a, b, f"{path}[{i}]")
    else:
        require(fresh == saved, f"{path}: recomputed {fresh!r}, found {saved!r}")


def main():
    sys.path.insert(0, str(INPUTS))
    sample = json.loads((INPUTS / "sample.json").read_bytes())
    labels = {code: row["kind"] for code, row in json.loads((INPUTS / "truth.json").read_bytes()).items()}
    require(Counter(labels.values()) == {"fail": 9, "pass": 3, "review": 2}, "unexpected labels")
    parents = {(seed, r): suite for seed in SEEDS for r, suite in enumerate(rotations(seed))}
    swaps = [(key, tag, child) for key, suite in parents.items() for tag, child in neighbours(suite)]
    suites = [ISOLATED, *parents.values(), *(child for _, _, child in swaps)]
    paths = set(COLD).union(*suites)
    report = {
        "packed_suites": len(parents),
        "matched_swaps": len(swaps),
        "unique_paths_including_controls": len(paths),
        "cohorts": {},
    }
    reference = None
    for group in ("matched", "regular", "rotated"):
        verdicts, controls, replay = evaluate(sample, group, labels, suites, paths)
        require(reference is None or verdicts == reference, f"suite verdicts differ in {group}")
        reference = verdicts
        report["cohorts"][group], witnesses = summarize(
            labels, parents, swaps, verdicts, controls, replay if group == "matched" else None
        )
        report.update(witnesses)

    # Only now consult the published evidence. Compare JSON types as well as values.
    require("example" in report and "equal_count" in report, "missing witness")
    saved = json.loads((HERE / "results.json").read_bytes(), object_pairs_hook=unique_fields)
    compare(json.loads(json.dumps(report)), saved)
    print(f"Verified {len(paths)} paths and {len(suites)} suites per buyer pair across three pairs.")
    changed = report["cohorts"]["matched"]["swaps_changing_any_fault"]
    print(f"{changed} of {len(swaps)} swaps change detection. Both full witness replays match.")


if __name__ == "__main__":
    main()

"""Finite baselines and sensitivity checks. All denominators are explicit."""

from collections import Counter, defaultdict
from dataclasses import replace
from fractions import Fraction
from itertools import combinations_with_replacement, product
from math import comb

from catalog import COLD, MENU, ROOT, fold, normalize
from solver import Matrix, Row, check, describe, load, obligations, search

from integrations.oscar_orders.adapter import PATHS


def scores(report):
    return {key: report[key] for key in ("calls", "sessions", "detected", "separated")}


def greedy(matrix, goal, cap=None):
    """Maximize newly met obligations per call. Tie by shorter path then lexical step order."""
    chosen = [r for r in matrix.rows if r.required]
    cost = sum(len(r.steps) for r in chosen)
    n = len(matrix.faults)
    covered = 0
    for row in chosen:
        covered |= obligations(row.verdicts, n, goal)
    options = [(row, obligations(row.verdicts, n, goal)) for row in matrix.rows if not row.required]
    while True:
        candidates = [
            (-Fraction((offer & ~covered).bit_count(), len(row.steps)), row.key, row, offer)
            for row, offer in options
            if offer & ~covered and (cap is None or cost + len(row.steps) <= cap)
        ]
        if not candidates:
            break
        _, _, row, offer = min(candidates)
        chosen.append(row)
        covered |= offer
        cost += len(row.steps)
    outcome = describe(matrix, chosen)
    return {**scores(outcome), "missed": outcome["missed"], "extra_paths": outcome["paths"][len(COLD) :]}


def score_suite(paths, matrix, known):
    rows = []
    for path in COLD + paths:
        cells = known[normalize(path)]
        verdicts = tuple(cells[c] for c in matrix.columns)
        if matrix.level == "path":
            verdicts = tuple(map(fold, verdicts))
        rows.append(Row(path, verdicts, len(path) == 1))
    return describe(matrix, rows)


def static_comparison(path_matrix, step_matrix, known, packed):
    archive = load(ROOT / "research/session_boundaries/results.json")["cohorts"]["matched"]
    result = {}
    for table in (path_matrix, step_matrix):
        isolated = score_suite(tuple(product(MENU, repeat=2)), table, known)
        primary = score_suite(PATHS, table, known)
        histogram = defaultdict(Counter)
        witness = None
        for seed, rotation, suite in packed:
            report = score_suite(suite, table, known)
            check(report["calls"] == 82, "Changed packed budget")
            histogram[str(report["detected"])][str(report["separated"])] += 1
            if not report["missed"] and report["unresolved"] and witness is None:
                witness = {"seed": seed, "rotation": rotation, "unresolved": report["unresolved"]}
        check(
            {k: sum(v.values()) for k, v in histogram.items()} == archive["packed_fault_counts"],
            "Packed detections differ from original study",
        )
        check(
            isolated["missed"] == [c for c in table.faults if archive["isolated"][c] != "fail"],
            "Isolated detections differ from original study",
        )
        result[table.level] = {
            "isolated": {**scores(isolated), "missed": isolated["missed"]},
            "original": {**scores(primary), "missed": primary["missed"]},
            "packed": {
                "suites": len(packed),
                "calls_per_suite": 82,
                "detected_then_separated": dict(histogram),
                "all_detected_but_indistinct_example": witness,
            },
        }
    return result


def random_shape(catalog, plans, matrix):
    """Count unordered, distinct raw draws of a fixed length profile, never compressed witnesses."""
    levels = {item["length"]: item for item in catalog["by_length"]}
    n = len(matrix.faults)
    base = 0
    for row in matrix.rows:
        if row.required:
            base |= obligations(row.verdicts, n, "diagnose")
    rows = {}
    for key in ("detect", "step"):
        (path,) = plans[key]["paths"][len(COLD) :]
        level = levels[len(path)]
        successes = level["raw_signatures"].get("1" * n, 0)
        rows[key] = {
            "extra_lengths": [len(path)],
            "suites": level["represented"],
            "detect_all": successes,
            "detect_and_separate_all": (
                level["raw_all_detected_by_step_separations"].get("36", 0) if key == "step" else 0
            ),
        }
    lengths = list(map(len, plans["diagnose"]["paths"][len(COLD) :]))
    check(lengths == [4, 5, 5], "Update matched sampling if winner shape changes")

    def masks(length):
        return {
            obligations(tuple(bits), n, "diagnose"): count
            for bits, count in levels[length]["raw_signatures"].items()
        }

    four, five = masks(4), masks(5)
    histogram = Counter()
    for a, b in combinations_with_replacement(five, 2):
        weight = comb(five[a], 2) if a == b else five[a] * five[b]
        for c, copies in four.items():
            score = base | a | b | c
            found = (score & ((1 << n) - 1)).bit_count()
            split = (score >> n).bit_count()
            histogram[found, split] += weight * copies
    total = 8**4 * comb(8**5, 2)
    check(sum(histogram.values()) == total, "Without-replacement counts disagree")
    rows["diagnose"] = {
        "extra_lengths": lengths,
        "suites": total,
        "detect_all": sum(k for (hits, _), k in histogram.items() if hits == n),
        "detect_and_separate_all": histogram[n, comb(n, 2)],
    }
    return rows


def ablation(matrix, goal):
    """Remove one known label, rerun the same selector, then examine its omitted column."""
    trials = {}
    original = {row.steps: row for row in matrix.rows}
    for i, held_out in enumerate(matrix.faults):
        rows = tuple(replace(r, verdicts=r.verdicts[:i] + r.verdicts[i + 1 :]) for r in matrix.rows)
        reduced = replace(matrix, faults=matrix.faults[:i] + matrix.faults[i + 1 :], rows=rows)
        plan = search(reduced, goal).best()
        check(plan["complete"], "Training objective not met")
        full = describe(matrix, [original[tuple(p)] for p in plan["paths"]])
        trials[held_out] = {
            "calls": plan["calls"],
            "held_out_detected": held_out not in full["missed"],
            "indistinct_from": [
                b if a == held_out else a for a, b in full["unresolved"] if held_out in (a, b)
            ],
        }
    return {
        "held_out_detected": sum(r["held_out_detected"] for r in trials.values()),
        "held_out_detected_and_distinct": sum(
            r["held_out_detected"] and not r["indistinct_from"] for r in trials.values()
        ),
        "trials": trials,
    }


def analyze(catalog, pm, sm, known, packed):
    path, step = Matrix.parse(pm), Matrix.parse(sm)
    jobs = {"detect": (path, "detect"), "diagnose": (path, "diagnose"), "step": (step, "diagnose")}
    plans, frontier, horizon, greedy_results, leave_one_out = {}, {}, {}, {}, {}
    for name, (table, goal) in jobs.items():
        exact = search(table, goal)
        winner = exact.best()
        plans[name] = winner
        frontier[name] = [
            {"budget": b, **scores(exact.best(b))} for b in range(len(COLD), winner["calls"] + 1)
        ]
        horizon[name] = []
        for k in range(1, 9):
            subset = replace(table, rows=tuple(r for r in table.rows if len(r.steps) <= k))
            answer = search(subset, goal).best()
            horizon[name].append({"max_length": k, **scores(answer)})
        greedy_results[name] = {
            "same_cap": greedy(table, goal, winner["calls"]),
            "unbounded": greedy(table, goal),
        }
        leave_one_out[name] = ablation(table, goal)
    return {
        "plans": plans,
        "budgets": frontier,
        "horizons": horizon,
        "greedy": greedy_results,
        "static": static_comparison(path, step, known, packed),
        "same_shape_uniform": random_shape(catalog, plans, path),
        "omit_one_label": leave_one_out,
    }

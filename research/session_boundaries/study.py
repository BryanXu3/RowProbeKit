"""Exact finite comparisons. Measurements use RowProbeKit plus a separate oracle."""

from collections import Counter

from design import EDGES, MENU, designs

from integrations.oscar_orders.adapter import adapt, make_trial
from integrations.oscar_orders.business import CODES, Sample, asset, ensure, factory
from integrations.oscar_orders.conditional import ledger_scores, path_table
from integrations.oscar_orders.study import handcheck
from rowprobekit import HistoryTrial, canonical
from rowprobekit.engine import worst
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS

COLD = tuple((step,) for step in MENU)
GROUPS = ("matched", "regular", "rotated")


def trial_for(pair, suite):
    plan = make_trial(pair).plan
    ensure(tuple(step["id"] for step in plan["steps"]) == MENU, "Wrong menu")
    return HistoryTrial({**plan, "paths": [list(path) for path in suite]})


def batches(pair, paths):
    chunk = []
    calls = len(COLD)
    for path in paths:
        if calls + len(path) > MAX_CALLS or len(chunk) + len(COLD) == MAX_PATHS:
            yield trial_for(pair, chunk)
            chunk, calls = [], len(COLD)
        chunk.append(path)
        calls += len(path)
    if chunk:
        yield trial_for(pair, chunk)


def measure(pair, cases):
    paths = set(EDGES)
    for _, _, suite, neighbours in cases:
        paths.update(suite)
        for _, neighbour in neighbours:
            paths.update(neighbour)
    table = path_table(pair, batches(pair, sorted(paths)))
    ensure(set(table) == paths.union(COLD), "Missing paths")
    return table


def score(table, suite):
    return {code: worst(table[p][code] for p in COLD + suite) for code in CODES}


def replay(pair, suite, lookup):
    """Execute an entire suite without sharing cached paths between designs."""
    trial = trial_for(pair, suite)
    logs, scores = {}, {}
    for code in ("reference", *CODES):
        log = trial.capture(code, adapt(factory(code, lookup)))
        paths = ledger_scores(pair, trial, log)
        ensure(
            sum(len(run["results"]) for run in log["runs"]) == 2 * trial.calls_per_pass,
            "Incomplete capture",
        )
        logs[code] = log["runs"][: len(trial.paths)]
        if code == "reference":
            ensure(set(paths.values()) == {"pass"}, "Wrong baseline")
            before = log
        else:
            reports = trial.assess_both(before, log)
            manual, _ = handcheck(pair, log)
            for mode, report in reports.items():
                ensure(report["verdict"] == manual[mode], "Ledger verdict differs")
            ensure(reports["full"]["verdict"] == worst(paths.values()), "Path verdict differs")
            scores[code] = manual["full"]
    return scores, logs


def witness(pair, example, shop=None):
    ledger = {
        (bill["buyer"], rank): (bill["order"], bill["pence"])
        for bills in pair
        for rank, bill in enumerate(bills, 1)
    }

    def lookup(buyer, rank):
        return ledger[buyer, rank]

    seed, offset, edit, code, first, second = example
    i, j, k = edit
    result = {"seed": seed, "rotation": offset, "paths": [i, j], "joint": k, "version": code, "arms": []}
    for suite, expected in (first, second):
        scores, logs = replay(pair, suite, lookup)
        ensure(scores == expected, "Suite differs from cached paths")
        if shop:
            ensure((scores, logs) == replay(pair, suite, shop.lookup), "Oscar capture differs")
        trace = {}
        for changed in CODES:
            if first[1][changed] == second[1][changed]:
                continue
            rows = []
            for pos in (i, j):
                idx = len(COLD) + pos
                events = logs[changed][idx]["results"]
                target = logs["reference"][idx]["results"]
                rows.append(
                    [
                        {"expected": a.get("sources", [None])[0], "actual": b.get("sources", [None])[0]}
                        for a, b in zip(target, events, strict=True)
                    ]
                )
            trace[changed] = rows
        result["arms"].append({"suite": [list(path) for path in suite], "verdicts": scores, "trace": trace})
    return result


def summarize(table, cases, labels):
    faulty = [code for code in CODES if labels[code]["kind"] == "fail"]
    ensure(len(faulty) == 9, "Fault set changed")
    totals, changes, cost = Counter(), Counter(), Counter()
    seeds = []
    example = equal_count = None
    parents = Counter()
    for seed, offset, suite, neighbours in cases:
        if offset == 0:
            seeds.append(Counter())
        parents["eligible"] += bool(neighbours)
        affected = False
        base = score(table, suite)
        covered = [code for code in faulty if base[code] == "fail"]
        totals.update(covered)
        seeds[-1].update(covered)
        cost[len(covered)] += 1
        for edit, alternate in neighbours:
            alt = score(table, alternate)
            changed = [code for code in faulty if base[code] != alt[code]]
            seeds[-1]["swaps"] += 1
            seeds[-1]["changed"] += bool(changed)
            affected |= bool(changed)
            changes.update(changed)
            changes["any"] += bool(changed)
            if changed:
                candidate = seed, offset, edit, changed[0], (suite, base), (alternate, alt)
                if example is None:
                    example = candidate
                delta = sum(alt[c] == "fail" for c in faulty) - len(covered)
                if delta == 0 and equal_count is None:
                    equal_count = candidate
                changes["more" if delta > 0 else "fewer" if delta < 0 else "same"] += 1
        parents["affected"] += affected
    controls = {code: sorted({row[code] for row in table.values()}) for code in CODES if code not in faulty}
    for code, observed in controls.items():
        allowed = {"pass", labels[code]["kind"]}
        ensure(set(observed) <= allowed, "Control mismatch")
    for code in faulty:
        ensure(all(row[code] != "review" for row in table.values()), "Evidence gap on a seeded fault")
    return (
        {
            "isolated": score(table, EDGES),
            "control_path_verdicts": controls,
            "packed_fault_counts": {str(k): v for k, v in sorted(cost.items())},
            "swaps_changing_any_fault": changes["any"],
            "swap_directions": {k: changes[k] for k in ("more", "fewer", "same")},
            "parents": dict(parents),
            "swaps_by_seed": [{"swaps": s["swaps"], "changed": s["changed"]} for s in seeds],
            "faults": {
                code: {
                    "packed_detections": totals[code],
                    "by_seed": [s[code] for s in seeds],
                    "swaps_changing_verdict": changes[code],
                }
                for code in faulty
            },
        },
        example,
        equal_count,
    )


def evaluate():
    cases = tuple(designs())
    sample = Sample()
    labels = asset("truth.json")
    result = {
        "packed_suites": len(cases),
        "matched_swaps": sum(len(n) for *_, n in cases),
        "cohorts": {},
        "example": None,
        "equal_count": None,
    }
    for group in GROUPS:
        pair = sample.pair(group, 1)
        table = measure(pair, cases)
        result["unique_paths_including_controls"] = len(table)
        report, example, equal_count = summarize(table, cases, labels)
        result["cohorts"][group] = report
        if example is not None and group == "matched":
            result["example"] = witness(pair, example)
        if equal_count is not None and group == "matched":
            result["equal_count"] = witness(pair, equal_count)
    return result


def verify_example(result, oscar=False, key="example"):
    claim = result[key]
    ensure(claim is not None, "No changed verdict in this study")
    seed, offset = claim["seed"], claim["rotation"]
    _, _, suite, neighbours = next(case for case in designs() if case[:2] == (seed, offset))
    edit = (*claim["paths"], claim["joint"])
    other = dict(neighbours)[edit]
    code = claim["version"]
    expected = [arm["verdicts"] for arm in claim["arms"]]
    ensure({row[code] for row in expected} == {"pass", "fail"}, "No verdict change")
    example = seed, offset, edit, code, (suite, expected[0]), (other, expected[1])
    sample = Sample()
    shop = sample.open() if oscar else None
    observed = witness(sample.pair("matched", 1), example, shop)

    ensure(canonical(claim) == canonical(observed), "Recorded witness differs")
    return shop.selects if shop else None

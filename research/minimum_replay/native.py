"""Check raw aliases and replay selected suites through RowProbeKit's native history harness."""

from hashlib import sha256
from itertools import product

from catalog import COLD, MENU, Ledger, fold, normalize
from solver import check

from integrations.oscar_orders.adapter import adapt, make_trial
from integrations.oscar_orders.business import CODES, factory
from integrations.oscar_orders.conditional import ledger_scores
from integrations.oscar_orders.study import native_event
from rowprobekit import HistoryTrial, canonical
from rowprobekit.history_report import cell_status
from rowprobekit.history_spec import MAX_CALLS, MAX_PATHS

DIGIT = {"fail": "1", "pass": "0", "review": "?"}
GROUPS = ("matched", "regular", "rotated")


def trial_for(pair, paths):
    plan = make_trial(pair).plan
    plan["paths"] = [list(path) for path in paths]
    trial = HistoryTrial(plan)
    check(trial.paths == COLD + tuple(paths), "Unexpected implicit paths")
    return trial


def capture(pair, trial, lookup):
    """Check the two complete captures against a ledger and grade individual calls."""
    codes = ("reference", *CODES)
    values = {p: {} for p in trial.paths}
    logs, before = {}, None
    total = 0
    for code in codes:
        log = trial.capture(code, adapt(factory(code, lookup)))
        scores = ledger_scores(pair, trial, log)
        total += sum(len(run["results"]) for run in log["runs"])
        logs[code] = log
        if code == "reference":
            check(set(scores.values()) == {"pass"}, "Bad reference")
            before = log
            continue
        report = trial.assess(before, log)
        for row in report["paths"]:
            path = tuple(row["path"])
            first, second = row["after"]
            cells = "".join(DIGIT[cell_status(cell)] for cell in first)
            check(first == second, "Nonrepeating verdicts")
            check(row["gate"] == scores[path] and DIGIT[row["gate"]] == fold(cells), "Gate mismatch")
            values[path][code] = cells
    check(total == 2 * len(codes) * trial.calls_per_pass, "Incomplete capture")
    return values, logs, total


def batches():
    paths, count = [], len(COLD)
    for length in range(2, 5):
        for path in product(MENU, repeat=length):
            if count + length > MAX_CALLS or len(paths) + len(COLD) >= MAX_PATHS:
                yield paths
                paths, count = [], len(COLD)
            paths.append(path)
            count += length
    yield paths


def check_short(pair, known):
    ledger = Ledger(pair)
    seen = set()
    receipt = sha256()
    calls = count = 0
    for chunk in batches():
        trial = trial_for(pair, chunk)
        table, logs, cost = capture(pair, trial, ledger.lookup)
        count += 1
        calls += cost
        for log in logs.values():
            receipt.update(canonical(log))
        for path, cells in table.items():
            check(cells == known[normalize(path)], f"Alias disagreement on {path}")
            check(path not in seen or path in COLD, "Duplicate raw path")
            seen.add(path)
    check(len(seen) == sum(8**i for i in range(1, 5)), "Incomplete raw menu")
    return {
        "group": "matched",
        "pair": 1,
        "raw_paths": len(seen),
        "batches": count,
        "versions_including_reference": len(CODES) + 1,
        "passes": 2,
        "actual_calls_including_repeated_cold": calls,
        "capture_sha256": receipt.hexdigest(),
    }


def divergence(trial, table, logs):
    """Expose only the first non-pass per fixture, including evidence gaps."""
    examples = {}
    for code in CODES:
        for index, path in enumerate(trial.paths):
            cells = table[path][code]
            if set(cells) == {"0"}:
                continue
            i = next(j for j, symbol in enumerate(cells) if symbol != "0")
            examples[code] = {
                "path": index + 1,
                "step": i + 1,
                "request": path[i],
                "outcome": cells[i],
                "expected": list(native_event(logs["reference"]["runs"][index]["results"][i])),
                "actual": list(native_event(logs[code]["runs"][index]["results"][i])),
            }
            break
    return examples


def replay(sample, plans, oscar=False):
    """All three first buyer pairs, each suite run anew. No results are shared between plans."""
    shop = sample.open() if oscar else None
    summaries, examples = {}, {}
    for group in GROUPS:
        pair = sample.pair(group, 1)
        ledger = Ledger(pair)
        summaries[group] = {}
        for name, solution in plans.items():
            paths = [tuple(s) for s in solution["paths"]]
            trial = trial_for(pair, paths[len(COLD) :])
            check(trial.paths == tuple(paths), "Incorrect mandatory controls or path order")
            table, logs, calls = capture(pair, trial, ledger.lookup)
            signatures = {
                level: {
                    c: "".join((fold(table[p][c]) if level == "path" else table[p][c]) for p in paths)
                    for c in CODES
                }
                for level in ("path", "step")
            }
            check(signatures[solution["level"]] == solution["signatures"], "Winner signature mismatch")
            if group == "matched":
                examples[name] = {
                    "path": signatures["path"],
                    "step": signatures["step"],
                    "first_nonpass": divergence(trial, table, logs),
                }
            else:
                check(
                    all(signatures[level] == examples[name][level] for level in signatures),
                    "Different winner signature on another pair",
                )
            row = {"actual_calls": calls, "events_sha256": sha256(canonical(logs)).hexdigest()}
            if shop:
                start = shop.selects, shop.lookups
                other = capture(pair, trial, shop.lookup)
                check((table, logs, calls) == other, "Actual Oscar events differ from the in-memory ledger")
                row["order_selects"] = shop.selects - start[0]
                check(row["order_selects"] == shop.lookups - start[1], "Unexpected SELECT count")
            summaries[group][name] = row
    return {"replays": summaries, "examples": examples}

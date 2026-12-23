"""Compare the fixed lookup plans. Summaries never re-label an incomplete call as a pass."""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from time import perf_counter

from rowprobekit import HistoryTrial, canonical

from . import plain
from .adapter import make_trial
from .business import CODES, COHORTS, ROOT, Sample, asset, capture, ensure, teaching_trial

VERDICTS = ("pass", "review", "fail")
MODES = ("reply", "full")
STRATEGIES = ("reset", "primary", "manual", "illustration")


def plan_for(pair, strategy):
    if strategy == "illustration":
        return teaching_trial(pair)
    trial = make_trial(pair)
    if strategy == "manual":
        plan = trial.plan
        plan["paths"] = [list(path) for path in plain.PATHS]
        return HistoryTrial(plan)
    ensure(strategy in ("primary", "reset"), "Unknown plan")
    return trial


def native_event(event):
    if event["status"] == "ok":
        (origin,) = event.get("sources", [None])
        return "ok", event["data"]["pence"], origin
    return event["status"], None, None


def handcheck(pair, log):
    """A separate oracle uses positions in the ledger, not the library's expectations."""
    reply = full = 0
    stats = Counter()
    for run in log["runs"]:
        if len(run["results"]) != len(run["path"]):
            full, reply = max(full, 1), max(reply, 1)
        for alias, event in zip(run["path"], run["results"], strict=False):
            who, n, tier = alias
            record = pair["AB".index(who)][int(n) - 1]
            state, amount, origin = native_event(event)
            if state == "unavailable":
                full, reply = max(full, 1), max(reply, 1)
                stats["unavailable"] += 1
            elif tier == "D":
                if state != "denied":
                    reply = full = 2
                    stats["block_error"] += 1
                else:
                    stats["blocked"] += 1
            elif state != "ok" or amount != record["pence"]:
                reply = full = 2
                stats["wrong_reply"] += 1
            elif origin is None:
                full = max(full, 1)
                stats["missing_origin"] += 1
            elif origin != record["order"]:
                full = 2
                stats["same_reply_wrong_order"] += 1
            else:
                stats["fulfilled"] += 1
    return {"reply": VERDICTS[reply], "full": VERDICTS[full]}, stats


def replay_plain(pair, log):
    """The independently written 22-call pure Python runner reads the identical captured events."""
    paths = iter(log["runs"])
    consumed = []

    def open_path():
        row = next(paths)
        events = iter(zip(row["path"], row["results"], strict=False))

        def observe(request):
            alias, event = next(events)
            who, rank, scope = alias
            expected = {
                "buyer": pair["AB".index(who)][int(rank) - 1]["buyer"],
                "rank": int(rank),
                "scope": "full" if scope == "F" else "blocked",
            }
            ensure(request == expected, "Replayed a response under a different request")
            consumed.append(alias)
            return native_event(event)

        return observe

    result = plain.run(pair, open_path)
    ensure(next(paths, None) is None, "Unconsumed paths in the hand-written replay")
    ensure(len(consumed) == sum(len(r["results"]) for r in log["runs"]), "Unconsumed observations")
    return result


def test_case(trial, pair, shop, strategy, code, before):
    observed, cost = capture(trial, code, shop, strategy == "reset")
    manual, events = handcheck(pair, observed)
    ensure(cost["calls"] == sum(events.values()), "Event count differs from calls")
    scores = {}
    examples = {}
    for mode in MODES:
        result = trial.assess(before, observed, outputs_only=mode == "reply")
        scores[mode] = result["verdict"]
        ensure(result["verdict"] == manual[mode], "Library and event oracle disagree")
        if scores[mode] != "pass":
            rows = [p for p in result["paths"] if p["gate"] == result["verdict"]]
            examples[mode] = min((row["path"] for row in rows), key=len)
    if strategy == "manual":
        replay = replay_plain(pair, observed)
        expected = {**scores, "calls": cost["calls"], "planned": cost["planned"]}
        ensure(replay == expected, "Pure Python replay differs")
    return observed, cost, scores, events, examples


def assess_pairs(sample, shop, group, strategy, *, make_plan=plan_for):
    codes = ("illustration",) if strategy == "illustration" else CODES
    reference = Counter()
    observed = Counter()
    receipt = hashlib.sha256()
    versions = {code: {"outcome_counts": Counter(), "counts": Counter(), "examples": {}} for code in codes}
    pairs = sample.cohorts[group]
    schedule = None
    for idx in range(1, len(pairs) + 1):
        pair = sample.pair(group, idx)
        trial = make_plan(pair, strategy)
        if schedule is None:
            schedule = trial.paths
        ensure(schedule == trial.paths, "Paths cannot change with the selected amounts")
        before, control = capture(trial, "reference", shop, strategy == "reset")
        ref_score, ref_events = handcheck(pair, before)
        ensure(set(ref_score.values()) == {"pass"}, "Stop on an unverified control")
        reference.update(control)
        reference.update(ref_events)
        receipt.update(canonical(before))
        for version in codes:
            after, cost, scores, events, examples = test_case(trial, pair, shop, strategy, version, before)
            receipt.update(canonical(after))
            row = versions[version]
            row["outcome_counts"].update(events)
            row["counts"].update(cost)
            observed.update(cost)
            for mode in MODES:
                row["counts"][mode + "_" + scores[mode]] += 1
                if mode in examples and mode not in row["examples"]:
                    row["examples"][mode] = {"pair": idx, "path": examples[mode]}
    for row in versions.values():
        for mode in MODES:
            row[mode] = next(v for v in reversed(VERDICTS) if row["counts"][mode + "_" + v])
    return {
        "pairs": len(pairs),
        "paths": list(map(list, schedule or [])),
        "reference": dict(reference),
        "candidate": dict(observed),
        "versions": {
            code: {**row, "outcome_counts": dict(row["outcome_counts"]), "counts": dict(row["counts"])}
            for code, row in versions.items()
        },
        "capture_digest": receipt.hexdigest(),
    }


def score(results, truth):
    for arms in results.values():
        for strategy, record in arms.items():
            if strategy == "illustration":
                continue
            ensure(set(truth) == set(record["versions"]), "Candidate key set changed")
            summary = {}
            for mode in MODES:
                found, missed, flagged, gaps, uncertain = [], [], [], [], []
                for code, item in record["versions"].items():
                    answer = item[mode]
                    expected = truth[code]["kind"]
                    if expected == "fail":
                        (found if answer == "fail" else missed).append(code)
                    elif expected == "pass" and answer != "pass":
                        flagged.append(code)
                    elif expected == "review" and answer == "review":
                        gaps.append(code)
                    if answer == "review":
                        uncertain.append(code)
                summary[mode] = {
                    "found": found,
                    "missed": missed,
                    "flagged_good": flagged,
                    "gaps_found": gaps,
                    "review": uncertain,
                }
            record["summary"] = summary


def evaluate(sample, shop, *, strategies=STRATEGIES, make_plan=plan_for, verbose=False):
    before = perf_counter()
    check = sample.reconcile(shop)
    groups, times = {}, {}
    for group in COHORTS:
        groups[group] = {}
        for strategy in strategies:
            start = perf_counter()
            row = assess_pairs(sample, shop, group, strategy, make_plan=make_plan)
            groups[group][strategy] = row
            times[f"{group}.{strategy}"] = round(perf_counter() - start, 5)
            if verbose:
                print(group, strategy, row["candidate"], times[f"{group}.{strategy}"], flush=True)
    score(groups, asset("truth.json"))
    result = {
        "inputs": hashlib.sha256((ROOT / "frozen.json").read_bytes()).hexdigest(),
        "reconciled": check,
        "groups": groups,
    }
    return result, {"elapsed": round(perf_counter() - before, 5), "arms": times}


def describe(result):
    for group, arms in result["groups"].items():
        for strategy, record in arms.items():
            if strategy == "illustration":
                values = record["versions"]["illustration"]["counts"]
                print(
                    group, strategy, "pairs found", values.get("reply_fail", 0), values.get("full_fail", 0)
                )
            else:
                values = record["summary"]
                print(
                    group,
                    strategy,
                    "reply/full",
                    *(len(values[key]["found"]) for key in MODES),
                    "missed",
                    values["full"]["missed"],
                    "flagged",
                    values["full"]["flagged_good"],
                    "gaps",
                    values["full"]["gaps_found"],
                )


def write_new(path, result):
    with path.open("x", encoding="utf-8", newline="\n") as out:
        json.dump(result, out, ensure_ascii=False, sort_keys=True, indent=2)
        out.write("\n")


def run(evaluator=evaluate, expected="results.json"):
    parser = argparse.ArgumentParser(description=__doc__)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--check", action="store_true")
    output.add_argument("--write", type=Path)
    parser.add_argument("--timing", type=Path, help="New file for measurements on this machine")
    args = parser.parse_args()
    sample = Sample()
    shop = sample.open()
    startup = {k: round(getattr(shop, k + "_seconds"), 5) for k in ("boot", "migrate", "load")}
    result, timing = evaluator(sample, shop, verbose=True)
    describe(result)
    print("Startup", startup, "replay", timing["elapsed"], "s")
    if args.check:
        ensure(canonical(result) == canonical(asset(expected)), "Results changed")
        print("OK · All live observations and checked decisions match")
    else:
        write_new(args.write, result)
    if args.timing:
        write_new(args.timing, {"startup": startup, **timing})


if __name__ == "__main__":
    run()

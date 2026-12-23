"""Post-hoc exact random-plan expectations on the original offline order ledger."""

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import pairwise
from math import comb
from pathlib import Path

from rowprobekit import canonical, schedule
from rowprobekit.engine import worst

from .adapter import adapt
from .business import CODES, ROOT, Sample, asset, ensure, factory
from .permutations import ORDERS, SCHEDULER, matched, scheduled
from .plans import BUDGETS
from .revisit import batches
from .study import handcheck, write_new


def ledger_scores(pair, trial, log):
    """Count a path once after confirming two complete, identical fresh sessions."""
    n = len(trial.paths)
    ensure(len(log["runs"]) == 2 * n, "Missing session")
    scores = {}
    for i, path in enumerate(trial.paths):
        first, second = log["runs"][i], log["runs"][n + i]
        ensure(first["path"] == second["path"] == list(path), "Changed sequence")
        ensure(first["results"] == second["results"], "Passes disagree")
        verdicts, events = handcheck(pair, {"runs": [first]})
        ensure(not events["unavailable"] and sum(events.values()) == len(path), "Incomplete path")
        scores[path] = verdicts["full"]
    return scores


def path_table(pair, trials):
    """Run the frozen handlers over a lookup map. The oracle reads bill positions directly."""
    ledger = {
        (bill["buyer"], rank): (bill["order"], bill["pence"])
        for bills in pair
        for rank, bill in enumerate(bills, 1)
    }

    def lookup(buyer, rank):
        return ledger[buyer, rank]

    table = {}
    for trial in trials:
        before = trial.capture("reference", adapt(factory("reference", lookup)))
        ensure(set(ledger_scores(pair, trial, before).values()) == {"pass"}, "Bad reference")
        rows = {path: {} for path in trial.paths}
        for code in CODES:
            log = trial.capture(code, adapt(factory(code, lookup)))
            scores = ledger_scores(pair, trial, log)
            report = trial.assess(before, log)
            gates = {tuple(row["path"]): row["gate"] for row in report["paths"]}
            ensure(gates == scores, "Ledger and library disagree")
            for path, score in scores.items():
                rows[path][code] = score
        for path, verdicts in rows.items():
            if path in table:
                ensure(len(path) == 1 and verdicts == table[path], "Unexpected duplicate")
            table[path] = verdicts
    return table


def authorization(path):
    return "".join(step[-1] for step in path)


def exposure(path):
    flags = authorization(path)
    return flags.count("F"), sum(a == b == "F" for a, b in pairwise(flags))


def strata(table, faults, key):
    """Keep all sufficient statistics for sampling paths without replacement."""
    pools = {}
    for path, verdicts in table.items():
        name = key(path)
        if name not in pools:
            pools[name] = {"n": 0, "bad": dict.fromkeys(faults, 0), "allowed": 0, "ff": 0}
        pool = pools[name]
        allowed, ff = exposure(path)
        pool["n"] += 1
        pool["allowed"] += allowed
        pool["ff"] += ff
        for code in faults:
            pool["bad"][code] += verdicts[code] == "fail"
    return pools


def expected(pools, draws):
    """Singleton groups are drawn in full, so any cold failure makes its miss probability zero."""
    misses = dict.fromkeys(next(iter(pools.values()))["bad"], Fraction(1))
    allowed = ff = Fraction()
    for name, k in draws.items():
        pool = pools[name]
        n = pool["n"]
        ensure(0 <= k <= n, "Invalid sample size")
        ways = comb(n, k)
        for code, bad in pool["bad"].items():
            misses[code] *= Fraction(comb(n - bad, k), ways)
        allowed += Fraction(k * pool["allowed"], n)
        ff += Fraction(k * pool["ff"], n)
    return {"allowed": allowed, "ff": ff, **{code: 1 - miss for code, miss in misses.items()}}


def observed(paths, table, faults):
    verdicts = {code: worst(table[path][code] for path in paths) for code in CODES}
    allowed, ff = zip(*(exposure(path) for path in paths), strict=True)
    counts = {code: int(verdicts[code] == "fail") for code in faults}
    return {"allowed": sum(allowed), "ff": sum(ff), **counts}, verdicts


def decimal(value):
    """Round a nonnegative rational directly to six places, ties to even."""
    whole, part = divmod(round(value * 1_000_000), 1_000_000)
    return f"{whole}.{part:06d}"


def means(rows, faults):
    def average(field):
        return sum((row[field] for row in rows), Fraction()) / len(rows)

    by_version = {code: average(code) for code in faults}
    return {
        "mean_found": decimal(sum(by_version.values())),
        "mean_allowed": decimal(average("allowed")),
        "mean_ff": decimal(average("ff")),
        "by_version": {code: decimal(value) for code, value in by_version.items()},
    }


def lengths(draws):
    counts = Counter()
    for flags, k in draws.items():
        counts[str(len(flags))] += k
    return counts


def compare(pair, budget, table, faults, pools, archive):
    rows = {"scheduler": [], "random": [], "length": [], "authorization": []}
    receipt = sha256()
    profiles = Counter()
    for index in ORDERS:
        # Start from the same eight steps independently at each budget. No retained paths.
        trial = scheduled(pair, budget, index)
        for arm, plan in (("scheduler", trial), ("random", matched(trial, index))):
            counts, verdicts = observed(plan.paths, table, faults)
            rows[arm].append(counts)
            receipt.update(canonical([index, plan.digest, verdicts]))
        draws = Counter(map(authorization, trial.paths))
        ensure(draws["F"] == draws["D"] == 4, "Missing cold controls")
        profiles[tuple(sorted(draws.items()))] += 1
        rows["length"].append(expected(pools["length"], lengths(draws)))
        strict = expected(pools["authorization"], draws)
        for field in ("allowed", "ff"):
            ensure(strict[field] == rows["scheduler"][-1][field], "Authorization mismatch")
        rows["authorization"].append(strict)

    ensure(receipt.hexdigest() == archive["paired_plans_and_verdicts_sha256"], "Plan receipt differs")
    for arm in ("scheduler", "random"):
        totals = {code: sum(row[code] for row in rows[arm]) for code in faults}
        ensure(totals == archive[arm]["found_by_version"], "Per-version totals differ")
        ensure(sum(totals.values()) == archive[arm]["found_total"], "Detection total differs")
    return {
        "calls_per_version_per_pass": budget,
        "paired_plans_and_verdicts_sha256": receipt.hexdigest(),
        "profiles": [{"draws": dict(items), "orders": n} for items, n in sorted(profiles.items())],
        **{arm: means(values, faults) for arm, values in rows.items()},
    }


def replay():
    pair = Sample().pair("regular", 1)
    truth = asset("truth.json")
    faults = [code for code in CODES if truth[code]["kind"] == "fail"]
    prior = asset("permutations.json")
    inputs = sha256((ROOT / "frozen.json").read_bytes()).hexdigest()
    scheduler = sha256(Path(schedule.__file__).read_bytes()).hexdigest()
    ensure(inputs == prior["inputs"], "Different frozen inputs")
    ensure(scheduler == SCHEDULER == prior["scheduler_sha256"], "Scheduler changed")
    ensure(prior["orders_per_arm"] == len(ORDERS) == 64, "Different declaration orders")
    versions = dict(Counter(row["kind"] for row in truth.values()))
    ensure(versions == prior["versions"] and set(truth) == set(CODES), "Version cohort differs")
    table = path_table(pair, batches(pair))
    ensure(Counter(map(len, table)) == {n: 8**n for n in range(1, 5)}, "Incomplete path table")
    pools = {
        "length": strata(table, faults, lambda path: str(len(path))),
        "authorization": strata(table, faults, authorization),
    }
    return {
        "post_hoc": True,
        "scope": "Regular pair 1, in-memory ledger, full evidence, rescheduled per budget. No new ORM runs.",
        "observed": ["scheduler", "random"],
        "expectations": ["length", "authorization"],
        "inputs": inputs,
        "scheduler_sha256": scheduler,
        "versions": versions,
        "passes": 2,
        "orders_per_arm": len(ORDERS),
        "paths_by_length": {key: row["n"] for key, row in pools["length"].items()},
        "strata": pools,
        "budgets": {
            str(budget): compare(pair, budget, table, faults, pools, prior["budgets"][str(budget)])
            for budget in BUDGETS
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    output = parser.add_mutually_exclusive_group(required=True)
    output.add_argument("--check", action="store_true")
    output.add_argument("--write", type=Path)
    args = parser.parse_args(argv)
    if args.write and (args.write.exists() or args.write.is_symlink()):
        parser.error("--write requires a new file")
    result = replay()
    if args.check:
        ensure(canonical(result) == canonical(asset("conditional.json")), "Conditional comparison changed")
        print("OK · Ledger, archived plans, verdicts and exact expectations agree")
    else:
        write_new(args.write, result)
    print("Budget | archived scheduler, random | expected length, authorization")
    for budget, row in result["budgets"].items():
        print(budget, *(row[arm]["mean_found"] for arm in result["observed"] + result["expectations"]))


if __name__ == "__main__":
    main()

"""Measure a shared plan on the same in-memory Oscar query. Does not contact a server."""

import argparse
import hashlib
import platform
from functools import partial
from importlib.metadata import version
from itertools import permutations
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

import rowprobekit as kit

from . import plain
from .adapter import adapt, make_trial
from .business import CODES, ROOT, Sample, ensure, factory
from .study import plan_for, write_new

CASES = (("regular", 1), ("regular", 2), ("matched", 1), ("rotated", 1))


def code_cost(path):
    lines = path.read_text(encoding="utf-8").splitlines()
    return {
        "physical": len(lines),
        "nonblank_noncomment": sum(
            bool(line.strip()) and not line.lstrip().startswith("#") for line in lines
        ),
    }


def _tick():
    return perf_counter_ns()


def _ms(start):
    return round((_tick() - start) / 1_000_000, 4)


def _manual(pair, lookup):
    scores = []
    for code in ("reference", *CODES):
        result = plain.run(pair, factory(code, lookup))
        scores.append([result[name] for name in ("full", "reply", "calls", "planned")])
    return scores


def _both(trial, reference, candidate, paired):
    if paired:
        report = trial.assess_both(reference, candidate)
        return report["full"], report["reply"]
    return trial.assess(reference, candidate), trial.assess(reference, candidate, outputs_only=True)


def _library(pair, lookup, *, paired=False):
    # Set the independent hand-written schedule before any measurements or assessment.
    trial = plan_for(pair, "manual")
    reference = trial.capture("reference", adapt(factory("reference", lookup)))
    scores = []
    for code in ("reference", *CODES):
        if code == "reference":
            candidate = {**reference, "build": "reference-check"}
        else:
            candidate = trial.capture(code, adapt(factory(code, lookup)))
        full, visible = _both(trial, reference, candidate, paired)
        counts = full["summary"]
        scores.append([full["verdict"], visible["verdict"], counts["after"]["calls"], counts["scheduled"]])
    return scores


def _traced(runner, pair, lookup):
    # Untimed diagnostic. Require equal request and response order, not just equal totals.
    trail = []

    def observe(buyer, rank):
        record = lookup(buyer, rank)
        trail.append([buyer, rank, *record])
        return record

    scores = runner(pair, observe)
    return [scores, trail]


def _batch(runner, cases, shop):
    selects = shop.selects
    start = _tick()
    data = [runner(pair, shop.lookup) for pair in cases]
    time_ms = _ms(start)
    return time_ms, data, shop.selects - selects


def _comparison(pair, shop, folder, paired):
    # This time includes applying both scoring rules. Serializing a report is measured separately.
    before = shop.selects
    start = _tick()
    trial = make_trial(pair)
    control = trial.capture("reference", adapt(factory("reference", shop.lookup)))
    candidate = trial.capture("v10", adapt(factory("v10", shop.lookup)))
    result, visible = _both(trial, control, candidate, paired)
    elapsed = _ms(start)
    begin = _tick()
    kit.save_history(result, folder)
    stored = _ms(begin)
    return {
        "compare_ms": elapsed,
        "save_ms": stored,
        "files": len(list(folder.iterdir())),
        "bytes": sum(f.stat().st_size for f in folder.iterdir()),
        "full": result["verdict"],
        "reply": visible["verdict"],
        "selects": shop.selects - before,
        "calls": sum(result["summary"][side]["calls"] for side in ("before", "after")),
    }


def summarize(values):
    return {"min": min(values), "median": round(median(values), 4), "max": max(values)}


def benchmark(sample, shop, rounds, *, methods=False):
    ensure(type(rounds) is int and 2 <= rounds <= 30 and rounds % 2 == 0, "Use an even count from 2 to 30")
    if methods:
        ensure(
            hasattr(kit.HistoryTrial, "assess_both") and rounds % 6 == 0,
            "Use v0.5 and a multiple of 6 for the crossover",
        )
    runners = {"manual": _manual, "library": _library}
    if methods:
        runners["paired"] = partial(_library, paired=True)
    cases = [sample.pair(*key) for key in CASES]
    for case in cases:
        control = _traced(_manual, case, shop.lookup)
        for runner in list(runners.values())[1:]:
            ensure(control == _traced(runner, case, shop.lookup), "Unequal workloads in warm-up")
    observed = []
    samples = []
    measurements = {k: [] for k in runners}
    sequences = list(permutations(runners))
    with TemporaryDirectory() as temp:
        for iteration in range(rounds):
            sequence = sequences[iteration % len(sequences)]
            record = {}
            for arm in sequence:
                elapsed, details, count = _batch(runners[arm], cases, shop)
                measurements[arm].append(elapsed)
                record[arm] = (details, count)
            ensure(all(item == record["manual"] for item in record.values()), "Different calls or results")
            observed.append(record["library"])
            samples.append(_comparison(cases[2], shop, Path(temp) / str(iteration), methods))
    ensure(all(x == observed[0] for x in observed), "Unstable decisions")
    ensure(
        all(
            {k: v for k, v in item.items() if not k.endswith("_ms")}
            == {k: v for k, v in samples[0].items() if not k.endswith("_ms")}
            for item in samples
        ),
        "Unstable receipt",
    )
    rows, selects = observed[0]
    summary = {name: summarize(times) for name, times in measurements.items()}
    one = {
        k: summarize([item[k] for item in samples]) if k.endswith("_ms") else v
        for k, v in samples[0].items()
    }
    return {
        "metadata": {
            "python": platform.python_version(),
            "os": platform.system(),
            "arch": platform.machine(),
            "kit": kit.__version__,
            "django": version("Django"),
            "oscar": version("django-oscar"),
        },
        "startup_seconds": {
            k: round(getattr(shop, k + "_seconds"), 5) for k in ("boot", "migrate", "load")
        },
        "code": {
            name: code_cost(ROOT / name) for name in ("shop.py", "adapter.py", "plain.py", "extract.py")
        },
        "iterations": rounds,
        "execution": "each of six arm orders in turn"
        if methods
        else "manual-first on odd rounds, library-first on even rounds",
        "cases": [list(c) for c in CASES],
        "plan": "manual",
        "versions_including_reference": 1 + len(CODES),
        "calls_per_arm": sum(cell[2] for case in rows for cell in case),
        "selects_per_arm": selects,
        "decisions_sha256": hashlib.sha256(kit.canonical(rows)).hexdigest(),
        "measurements_ms": measurements,
        "summary_ms": summary,
        "single_comparison": one,
        "comparison_samples": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--out", type=Path, help="Optional new timing JSON. Results vary by machine.")
    parser.add_argument(
        "--compare-methods",
        action="store_true",
        help="Compare separate and paired scoring as well. Use --rounds 12.",
    )
    args = parser.parse_args()
    sample = Sample()
    result = benchmark(sample, sample.open(), args.rounds, methods=args.compare_methods)
    if args.out:
        write_new(args.out, result)
    print("Per arm", result["calls_per_arm"], "calls,", result["selects_per_arm"], "SELECTs")
    print(result["metadata"], result["code"])
    print("ms", result["summary_ms"], "\nOne comparison", result["single_comparison"])


if __name__ == "__main__":
    main()

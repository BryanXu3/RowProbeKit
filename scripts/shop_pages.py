"""Compile a small, checked projection of the actual local Oscar replays. No live DB in the page."""

import json
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from math import isfinite
from statistics import median

from integrations.drf_orders.audit import checked as check_order_api
from integrations.drf_orders.latest.audit import checked as check_latest
from integrations.drf_orders.ledger.audit import checked as check_ledger
from integrations.drf_orders.ledger.audit import checked_timing as check_ledger_timing
from integrations.drf_orders.windows.audit import checked as check_windows
from integrations.oscar_commits.outbox import check_rows as check_outbox
from integrations.oscar_commits.study import ROOT as TX_FOLDER
from integrations.oscar_commits.study import check_rows
from integrations.oscar_freshness.service import ROOT as TIME_FOLDER
from integrations.oscar_freshness.service import windows
from integrations.oscar_freshness.study import predict
from integrations.oscar_orders.benchmark import code_cost, summarize
from integrations.oscar_orders.business import CODES, COHORTS, ROOT, Sample, asset, ensure
from integrations.oscar_orders.conditional import decimal, expected, lengths, means
from integrations.oscar_orders.regression import ARMS, BUDGET, REQUIRED, retained
from integrations.oscar_orders.study import score
from integrations.oscar_orders.traces import collect
from integrations.oscar_page.amounts.coverage_audit import validate as verify_coverage
from integrations.oscar_page.amounts.verify import validate as verify_amounts
from integrations.oscar_page.fields import FORMAT as FIELD_FORMAT
from integrations.oscar_page.fields import FULL, NEEDED, validate_comparison
from integrations.oscar_page.fields import validate_timing as check_field_timing
from integrations.oscar_page.measure import validate_timing as check_page_timing
from integrations.oscar_page.rollup import EXAMPLE as ROLLUP_EXAMPLE
from integrations.oscar_page.rollup import FORMAT as TOTAL_FORMAT
from integrations.oscar_page.rollup import validate as check_rollups
from integrations.oscar_page.rollup_cost import validate_timing as check_rollup_timing
from integrations.oscar_page.study import ROOT as PAGES
from integrations.oscar_page.study import validate as check_pages
from integrations.oscar_page.units import units
from integrations.oscar_reads.benchmark import check_timing
from integrations.oscar_reads.case import FORMAT as READ_FORMAT
from integrations.oscar_reads.study import ROOT as READ_ROOT
from integrations.oscar_reads.study import STEPS, validate
from integrations.oscar_stdio.measure import validate as verify_transport_time
from integrations.oscar_stdio.playback import ROOT as WIRE
from integrations.oscar_stdio.reconcile import summary as transport_summary
from rowprobekit import canonical, load, validate_history


class Ledger:
    """An independent portable cross-check; no simulation substituted for the archived ORM replays."""

    def __init__(self, sample):
        self.lookups = self.selects = 0
        self.bills = sample.bills

    def lookup(self, buyer, rank):
        row = self.bills[buyer][rank - 1]
        self.lookups += 1
        self.selects += 1
        return row["order"], row["pence"]


def _traces(sample):
    data = asset("traces.json")
    ensure(canonical(data) == canonical(collect(sample, Ledger(sample))), "Focused Oscar receipts differ")
    for group in COHORTS:
        for row in data["groups"][group]:
            for code in ("v01", "v12"):
                for mode in ("reply", "full"):
                    report = data["reports"][row[code][mode]]
                    validate_history({**report, "plan_sha256": row["digest"]})
                    ensure(
                        report["after"] == code and report["outputs_only"] == (mode == "reply"),
                        "Wrong receipt",
                    )
    return data


def _scored(sample):
    primary, auto = asset("results.json"), asset("plans.json")
    regression = asset("regression.json")
    truth = asset("truth.json")
    h = sha256((ROOT / "frozen.json").read_bytes()).hexdigest()
    for data in (primary, auto, regression):
        ensure(
            data["inputs"] == h and data["reconciled"]["lookups"] == len(sample.rows), "Old study inputs"
        )
        saved = canonical(data["groups"])
        score(data["groups"], truth)
        ensure(canonical(data["groups"]) == saved, "Review version scores")
    reviewed = {}
    for group, people in sample.cohorts.items():
        rows = {**primary["groups"][group], **auto["groups"][group], **regression["groups"][group]}
        reviewed[group] = {}
        for key, expected_found in zip(
            ("reset", "primary", "manual", "22", "44", "88", *ARMS), (2, 5, 5, 6, 7, 8, 6, 8), strict=True
        ):
            elem = rows[key]
            n = len(people)
            per_pass = sum(map(len, elem["paths"]))
            if key in ARMS:
                paths = [list(path) for path in retained(sample.pair(group, 1), key).paths]
                ensure(per_pass == BUDGET and paths == elem["paths"], "Regression schedule changed")
                ensure(
                    paths[: len(rows["primary"]["paths"])] == rows["primary"]["paths"], "Original path lost"
                )
                if key == "pinned":
                    ensure(
                        tuple(map(tuple, paths[-len(REQUIRED) :])) == REQUIRED, "Missing a mandatory path"
                    )
                    ensure(elem["summary"]["full"]["missed"] == ["v13"], "Review remaining gap")
            else:
                ensure(per_pass == (int(key) if key.isnumeric() else 22), "Unexpected budget")
            ensure(n == elem["pairs"] and set(elem["versions"]) == set(CODES), "Wrong cohort size")
            ensure(len(elem["summary"]["full"]["found"]) == expected_found, "Review narrative")
            versions = {}
            for code, result in elem["versions"].items():
                counts = result["counts"]
                ensure(
                    counts["calls"] == sum(result["outcome_counts"].values()) == 2 * per_pass * n,
                    "Call accounting error",
                )
                for mode in ("reply", "full"):
                    values = [counts.get(mode + "_" + k, 0) for k in ("pass", "review", "fail")]
                    ensure(sum(values) == n, "Pair count mismatch")
                    expected_gate = "fail" if values[2] else "review" if values[1] else "pass"
                    ensure(result[mode] == expected_gate, "Inconsistent score")
                versions[code] = {k: result[k] for k in ("reply", "full", "examples")}
            expected_totals = {"calls": 2 * per_pass * n * len(CODES)}
            expected_totals["planned"] = expected_totals["calls"]
            expected_totals["selects"] = sum(
                record["counts"]["selects"] for record in elem["versions"].values()
            )
            for record in elem["versions"].values():
                m = record["counts"]
                ensure(
                    0 <= m["selects"] <= m["calls"] == m["planned"],
                    "Unexpected workload for this candidate",
                )
            ensure(
                canonical(elem["candidate"]) == canonical(expected_totals),
                "Candidate calls or SELECT count mismatch",
            )
            allowed = 2 * n * sum(key.endswith("F") for path in elem["paths"] for key in path)
            ensure(
                elem["reference"]
                == {
                    "calls": 2 * per_pass * n,
                    "planned": 2 * per_pass * n,
                    "fulfilled": allowed,
                    "selects": allowed,
                    "blocked": 2 * per_pass * n - allowed,
                },
                "Unexpected reference workload",
            )
            reviewed[group][key] = {
                "cost": elem["candidate"],
                "versions": versions,
                "summary": elem["summary"],
                "steps": elem["paths"][8:],
                "perPass": per_pass,
                "reference": elem["reference"],
            }
    return reviewed


def _fresh():
    entries = windows()
    source = load(TIME_FOLDER / "windows.json")
    data = load(TIME_FOLDER / "results.json")
    delay = load(TIME_FOLDER / "delay.json")
    ensure(
        sha256((TIME_FOLDER / "windows.json").read_bytes()).hexdigest() == data["windows_sha256"],
        "Archive mismatch",
    )
    ensure(
        sha256((TIME_FOLDER / "DELAY.md").read_bytes()).hexdigest() == delay["protocol"],
        "Delay protocol changed",
    )
    ensure(data["accounts"] == delay["accounts"] == len(entries), "Different window counts")
    for key, policy in data["policies"].items():
        hits = 0
        for clock, recorded in policy.items():
            expected = Counter(orders=0, amounts=0, hidden=0, ok=0)
            for item in entries:
                hit, order, amount = predict(key, clock, item)
                hits += hit
                expected.update(
                    orders=int(order),
                    amounts=int(amount),
                    hidden=int(order and not amount),
                    ok=int(not order),
                )
            ensure(recorded == dict(expected), "Clock outcome mismatch")
        ensure(
            data["costs"][key] == {"calls": 18 * len(entries), "selects": 18 * len(entries) - 2 * hits},
            "Read cost mismatch",
        )
    for key, record in delay["policies"].items():
        for minute, item in record["observed"].items():
            end = int(minute)
            wrong = [
                a == b
                for d, a, b in entries
                if d + end < 15 and (key == "absent" or key == "delayed" and end < 5)
            ]
            ensure(
                item == {"orders": len(wrong), "amounts": len(wrong) - sum(wrong), "hidden": sum(wrong)},
                "Delay outcome mismatch",
            )
    return {
        "population": source["population"],
        "records": len(entries),
        "equal": data["same_amount"],
        "time": data["policies"],
        "costs": data["costs"],
        "delay": delay["policies"],
        "versions": data["versions"],
    }


def _verify_batch(run, iterations, arms):
    """Rebuild all summary columns from the archived measurements, including single reports."""

    def timings(reads):
        ensure(
            len(reads) == iterations
            and all(type(x) in (int, float) and 0 < x and isfinite(x) for x in reads),
            "Unexpected timing samples",
        )
        return summarize(reads)

    ensure(iterations == run["iterations"] and set(run["measurements_ms"]) == arms, "Unexpected study arms")
    ensure(
        run["summary_ms"] == {k: timings(v) for k, v in run["measurements_ms"].items()},
        "Changed batch summary",
    )
    samples = run["comparison_samples"]
    ensure(len(samples) == iterations, "Missing comparison sample")
    fixed = {"bytes": 144077, "calls": 88, "files": 4, "full": "fail", "reply": "pass", "selects": 60}
    for row in samples:
        ensure(
            {k: v for k, v in row.items() if k not in ("compare_ms", "save_ms")} == fixed,
            "Unexpected report workload",
        )
    stats = {key: timings([row[key] for row in samples]) for key in ("compare_ms", "save_ms")}
    ensure(run["single_comparison"] == {**fixed, **stats}, "Changed single comparison")
    ensure(run["calls_per_arm"] == 2640 and run["selects_per_arm"] == 1464, "Workload changed")


def _cost():
    source = asset("crossover.json")
    first = asset("first_use.json")
    stages = first["stages"]
    total = sum(stages[k]["seconds"] for k in ("create", "deps", "run"))
    ensure(round(total, 5) == first["first_result_seconds"], "Inconsistent setup time")
    sample = asset("traces.json")["groups"]["matched"][0]
    ensure(first["entry"]["plan_sha256"] == sample["digest"], "Onboarding example changed")
    for item in ("create", "deps", "run", "tx", "additional", "check"):
        ensure(stages[item]["exit"] == int(item == "run"), "Unexpected first use outcome")
    for path in (ROOT / "requirements.txt", ROOT / "sample.json", TIME_FOLDER / "requirements.txt"):
        ensure(
            first["inputs_sha256"][path.relative_to(ROOT.parents[1]).as_posix()]
            == sha256(path.read_bytes()).hexdigest(),
            "Onboarding inputs changed",
        )
    prior = asset("benchmark.json")
    ensure(prior["decisions_sha256"] == source["decisions_sha256"], "Benchmark scoring differs")
    _verify_batch(source, 12, {"manual", "library", "paired"})
    _verify_batch(prior, 10, {"manual", "library"})
    for filename, size in source["code"].items():
        ensure(code_cost(ROOT / filename) == size, "Report the changed integration size")
    data = load(ROOT.parent / "oscar_mcp/results.json")
    counts = Counter()
    for cohort in data["groups"].values():
        for row in cohort.values():
            counts.update(row)
    ensure(dict(counts) == data["totals"], "MCP count discrepancy")
    return {
        "batch": source,
        "setup": first,
        "first": prior["summary_ms"],
        "mcp": data["totals"],
        "startup": asset("first_timing.json")["startup"],
    }


def _revisit():
    revisit = asset("revisit.json")
    record = revisit["regular_pair_1"]
    ensure(revisit["post_hoc"] and record["unique_paths"] == 4680, "Check revisit scope")
    for length, counts in record["by_length"].items():
        ensure(counts["paths"] == 8 ** int(length), "Incomplete order enumeration")
        ensure(counts["v06_full_fail"] == (8 if length == "4" else 0), "Revisit result changed")
        ensure(counts["v12_full_fail"] == 0, "Correct control failed")
    for key, row in revisit["groups"].items():
        paths = row["continuous"]
        ensure(paths["v06_full_fail"] == row["pairs"], "Incomplete revisit")
        ensure(paths["v06_reply_fail"] == row["pairs"] - int(key == "regular"), "Revisit reply changed")
    return revisit


def _reads(sample):
    checks = validate(load(READ_ROOT / "results.json"), sample)
    costs = check_timing(json.loads((READ_ROOT / "benchmark.json").read_bytes()))
    delta = [
        ms - base
        for ms, base in zip(costs["elapsed_ms"]["score"], costs["elapsed_ms"]["plain"], strict=True)
    ]
    return {
        **checks,
        "format": READ_FORMAT,
        "sequence": list(STEPS),
        "calls": costs["calls_per_arm"],
        "rounds": costs["rounds"],
        "ms": {key: f"{value:.2f}" for key, value in costs["median_ms"].items()},
        "delta": f"{median(delta):.2f}",
        "range": [f"{f(delta):.2f}" for f in (min, max)],
        "lines": {key: row["nonblank_noncomment"] for key, row in costs["code"].items()},
    }


def _storefront():
    pages = check_pages(load(PAGES / "results.json"))
    checking = check_page_timing(load(PAGES / "timing.json"))
    fields = validate_comparison(load(PAGES / "fields.json"))
    batch = check_field_timing(load(PAGES / "field_timing.json"))
    rollup = check_rollups(load(PAGES / "rollup.json"))
    times = load(PAGES / "rollup_timing.json")
    check_rollup_timing(times)
    ensure(rollup["protocol"] == times["protocol"], "Unexpected rollup timing protocol")
    for key in ("customers", "pages", "orders", "lines", "items"):
        ensure(times[key] == batch[key], "Different timing samples")
    for method in rollup["methods"].values():
        for key in ("selects", "line_selects", "delivered", "requests"):
            ensure(method[key] == fields["methods"]["lean"][key], "Different rollup work")
    for key in ("customers", "pages", "orders"):
        ensure(pages[key] == fields[key], "History samples differ")
    for key, value in pages["native"].items():
        ensure(value == fields["methods"]["original"][key], "Unexpected change to the native workload")
    ensure(
        batch["pages"] * 2 == checking["requests"] and batch["orders"] * 2 == checking["displayed"],
        "Different timing workloads",
    )

    def milliseconds(ns):
        return {k: f"{value / 1_000_000:.2f}" for k, value in ns.items()}

    return {
        "pages": pages,
        "fields": fields,
        "rollup": rollup,
        "rollup_format": TOTAL_FORMAT,
        "rollup_ms": milliseconds(times["median_ns"]),
        "rollup_delta": f"{times['delta_ns'] / 1_000_000:+.2f}",
        "example_lines": units()[ROLLUP_EXAMPLE],
        "format": FIELD_FORMAT,
        "columns": list(FULL),
        "needed": list(NEEDED),
        "requests": checking["requests"],
        "check_ms": milliseconds(checking["summary"]["median_ns"]),
        "check_delta": milliseconds(checking["summary"]["vs_native_ns"]["checked"]),
        "field_ms": milliseconds(batch["median_ns"]),
        "field_delta": {k: milliseconds(value) for k, value in batch["delta_ns"].items()},
        "code": {k: v["nonblank_noncomment"] for k, v in checking["code"].items()},
    }


def _wire(reads):
    result = load(WIRE / "results.json")
    timing = verify_transport_time(load(WIRE / "timing.json"))
    expected = transport_summary("full", result["groups"], result["mcp_protocol"])
    ensure(canonical(expected) == canonical(result), "Unexpected transport result")
    ensure(result["mcp_protocol"] == timing["verified_per_round"]["mcp_protocol"], "Protocol changed")
    counts = result["per_transport"]
    ensure(all(counts[k] == v for k, v in reads["totals"].items()), "Different direct workload")
    hidden = {}
    for key, group in reads["groups"].items():
        hidden[key] = {
            mode: group["pairs"]
            * sum(step["other"] for step in record["steps"] if step["gates"]["reply"] == "pass")
            for mode, record in group["per_pair"].items()
        }
        ensure(
            sum(hidden[key].values()) == result["groups"][key]["unseen_in_reply"], "Hidden count mismatch"
        )
    hidden["all"] = dict(sum((Counter(v) for v in hidden.values()), Counter()))
    ensure(sum(hidden["all"].values()) == counts["unseen_in_reply"], "Total hidden count mismatch")
    stats = timing["summary"]
    return {
        "counts": counts,
        "groups": result["groups"],
        "hidden": hidden,
        "ms": {k: f"{v / 1e6:.2f}" for k, v in stats["medians_ns"].items()},
        "ready": f"{stats['medians_ns']['startup'] / 1e9:.2f}",
        "protocol": result["mcp_protocol"],
        "sdk": result["sdk"],
        "calls": timing["verified_per_round"]["per_transport"]["calls"],
        "rounds": len(timing["first"]),
        "percentiles": {
            arm: {k: f"{stats[arm + '_calls'][k + '_ns'] / 1e6:.3f}" for k in ("p50", "p95")}
            for arm in ("direct", "stdio")
        },
    }


def _conditional(study):
    """Recompute both control expectations from the archived path frequencies."""
    data = asset("conditional.json")
    ensure(
        data["post_hoc"] is True and data["orders_per_arm"] == study["orders_per_arm"] == 64, "Wrong scope"
    )
    for field in ("inputs", "scheduler_sha256", "versions"):
        ensure(data[field] == study[field], "Different schedules or candidates")
    faults = [key for key, value in asset("truth.json").items() if value["kind"] == "fail"]
    ensure(set(data["budgets"]) == set(study["budgets"]) == {"22", "44", "88"}, "Budget mismatch")
    rows = {}
    for key, info in data["budgets"].items():
        prior = study["budgets"][key]
        ensure(
            info["calls_per_version_per_pass"] == int(key) == prior["calls_per_version_per_pass"],
            "Wrong budget",
        )
        ensure(
            info["paired_plans_and_verdicts_sha256"] == prior["paired_plans_and_verdicts_sha256"],
            "Plan receipt changed",
        )
        for arm in ("scheduler", "random"):
            by_code = prior[arm]["found_by_version"]
            ensure(
                set(by_code) == set(faults) and prior[arm]["found_total"] == sum(by_code.values()),
                "Incorrect score total",
            )
            ensure(info[arm]["mean_found"] == decimal(Fraction(sum(by_code.values()), 64)), "Mean changed")
            ensure(
                info[arm]["by_version"] == {k: decimal(Fraction(x, 64)) for k, x in by_code.items()},
                "Version counts changed",
            )
        samples = {"authorization": [], "length": []}
        for profile in info["profiles"]:
            draws, n = profile["draws"], profile["orders"]
            ensure(type(n) is int and 0 < n <= 64 and draws["D"] == draws["F"] == 4, "Invalid profile")
            ensure(sum(len(k) * v for k, v in draws.items()) == int(key), "Budget changed")
            for arm, counts in (("authorization", draws), ("length", lengths(draws))):
                samples[arm].extend([expected(data["strata"][arm], counts)] * n)
        for arm, values in samples.items():
            ensure(len(values) == 64 and means(values, faults) == info[arm], "Control expectation differs")
        for field in ("mean_allowed", "mean_ff"):
            ensure(info["scheduler"][field] == info["authorization"][field], "Different opportunities")
        rows[key] = {arm: info[arm] for arm in ("scheduler", "random", "length", "authorization")}
    return rows


def shop_pages():
    sample = Sample()
    commits = load(TX_FOLDER / "results.json")
    check_rows(commits, windows())
    recovery = load(TX_FOLDER / "outbox.json")
    check_outbox(recovery, windows())
    study = asset("permutations.json")
    keep = asset("retention.json")
    ensure(study["orders_per_arm"] == keep["orders"] == 64, "Unexpected comparison count")
    reads = _reads(sample)
    synthetic = load(PAGES / "amounts/results.json")
    aggregate = load(PAGES / "amounts/aggregate.json")
    verify_amounts(synthetic, aggregate)
    coverage = load(PAGES / "amounts/coverage.json")
    verify_coverage(coverage)
    return {
        "amounts": {"synthetic": synthetic, "aggregate": aggregate, "coverage": coverage},
        "api": check_order_api(),
        "latest": check_latest(),
        "windows": check_windows(),
        "ledger": {"results": check_ledger(), "timing": check_ledger_timing()},
        "source": sample.stats,
        "focus": _traces(sample),
        "reads": reads,
        "store": _storefront(),
        "wire": _wire(reads),
        "scores": _scored(sample),
        "truth": asset("truth.json"),
        "timing": _fresh(),
        "commits": commits,
        "revisit": _revisit(),
        "recovery": recovery,
        "cost": json.loads(json.dumps(_cost()), parse_float=str),
        "conditional": _conditional(study),
        "retained": keep["summary"],
    }

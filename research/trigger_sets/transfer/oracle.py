"""Cross-check all cells and counts from fresh native handlers, without history scoring."""

from collections import Counter, defaultdict

from integrations.oscar_orders.variants import CODES, make
from research.trigger_sets.audit import check


def native(orders, held, word):
    handle = make(held, orders.lookup)
    cells = []
    for alias in word:
        expected = orders.expected[alias]
        reply = handle(orders.requests[alias])
        if reply == expected:
            cells.append("pass")
        elif reply[:2] == expected[:2] and reply[0] == "ok" and reply[2] is None:
            cells.append("review")
        else:
            cells.append("fail")
    return tuple(cells)


def families(choice, cold):
    # Construct independent mathematical sets. There is no special cold-only path type.
    one, many, full = {choice.shortest}, set(choice.minima), {choice.full}

    def project(paths):
        return paths | {(alias,) for word in paths for alias in word}

    return {
        "original": cold | full,
        "shortest": cold | one,
        "minimal": cold | many,
        "combined": cold | full | many,
        "focused_trial": project(one),
        "minimal_trial": project(many),
    }


def verify(orders, catalog, traces, report):
    bad, gaps = defaultdict(set), defaultdict(set)
    for held, index in traces.items():
        for word, observed in index.items():
            cells = native(orders, held, word)
            check(cells == observed, "Direct handler and history cells disagree")
            if "fail" in cells:
                bad[held].add(word)
            elif "review" in cells:
                gaps[held].add(word)

    cold = {(alias,) for alias in orders.requests}
    suites = defaultdict(lambda: defaultdict(set))
    tables = defaultdict(Counter)
    costs = Counter()
    by_train, sensitivity, positions, controls_only = Counter(), Counter(), Counter(), Counter()
    earlier_only = disagreements = costlier = 0

    def record(train, schedules, group, choice=None):
        nonlocal earlier_only, disagreements
        for held in set(CODES) - {train}:
            results = {}
            for policy, paths in schedules.items():
                check(paths <= traces[held].keys(), "Missing held-out replay")
                if not paths.isdisjoint(bad[held]):
                    result = "fail"
                else:
                    result = "pass" if paths.isdisjoint(gaps[held]) else "review"
                results[policy] = result
                warm = paths - cold
                controls = len(paths & cold)
                batches = len(range(0, len(warm), 512)) or 1
                costs[group, policy] += 4 * (controls * batches + sum(map(len, warm)))
                if group == "policies" and result == "fail":
                    by_train[train, policy] += 1
            for policy, result in results.items():
                tables[group, policy][results["original"], result] += 1
            if choice is None:
                continue
            disagreements += results["minimal"] != results["shortest"]
            baseline = "fail" if cold & bad[held] else "review" if cold & gaps[held] else "pass"
            controls_only[baseline] += 1
            if baseline == "pass" and len(choice.shortest) != 1:
                sensitivity["comparisons"] += 1
                sensitivity["original_fail"] += results["original"] == "fail"
                sensitivity["minimal_fail"] += results["minimal"] == "fail"
            if choice.full in bad[held] and not cold & bad[held]:
                cells = traces[held][choice.full]
                earlier_only += cells[-1] != "fail"
                if results["minimal"] != "fail":
                    if "fail" in cells[: choice.at - 1]:
                        positions["before"] += 1
                    else:
                        positions["at" if cells[choice.at - 1] == "fail" else "after"] += 1

    for choice in catalog:
        sets = families(choice, cold)
        costlier += sum(map(len, sets["minimal"] - cold)) > len(choice.full)
        record(choice.train, sets, "policies", choice)
        for policy, words in sets.items():
            suites[choice.train][policy].update(words)
    check(controls_only == report["cold_only"], "Cold baseline disagreement")
    check(disagreements == report["shortest_minimal_disagreements"], "Minimum gate disagreement")
    check(costlier == report["minimal_costlier_than_full_training_cases"], "Minimum duration disagreement")
    check(positions == report["minimal_misses_by_first_failure"], "Loss position disagreement")
    check(earlier_only == report["original_fail_before_last_only"], "Earlier error disagreement")
    check(
        sensitivity == report["non_singleton_training_and_clean_held_controls"], "Cold control disagreement"
    )
    for train, suite in suites.items():
        record(train, suite, "pooled")
        for policy in suite:
            check(
                report["by_training_handler"][train][policy + "_fail"] == by_train[train, policy],
                "Training stratum disagreement",
            )
    for (group, policy), pairs in tables.items():
        summary = report[group][policy]
        check(costs[group, policy] == summary["calls"], "Deployment cost disagreement")
        check(
            pairs.total() == report["comparisons" if group == "policies" else "pooled_comparisons"],
            "Wrong number of holdouts",
        )
        for result in ("pass", "review", "fail"):
            check(
                sum(n for (_, b), n in pairs.items() if b == result) == summary[result],
                "Verdict disagreement",
            )
            for origin in {"pass", "review", "fail"} - {result}:
                check(pairs[origin, result] == summary[f"{origin}_to_{result}"], "Transition disagreement")

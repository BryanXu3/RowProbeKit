"""Generate actual SQLite traces for each built-in query workbench setting."""

from __future__ import annotations

from rowprobekit import QueryExample, canonical
from rowprobekit.lookup_sequence import sequence_template
from rowprobekit.query import MAX_NEGATIVE_KEY, MAX_PLAN, METHODS, SAMPLES, pickup_fixture, query_template
from rowprobekit.wire import validate_report


def query_data(example, scenarios):
    if {**example, "omit": ["ticket"]} != pickup_fixture("original") or tuple(
        s["id"] for s in scenarios
    ) != SAMPLES:
        raise ValueError("The packaged pickup fixtures no longer match this page")
    index, seen = {}, {}
    reports = []
    for sample in SAMPLES:
        fixture = pickup_fixture(sample)
        for bits in range(1 << len(fixture["match"])):
            fixture["omit"] = [k for j, k in enumerate(fixture["match"]) if bits & (1 << j)]
            for method in METHODS:
                for switch in range(4):
                    presence, missing = bool(switch & 1), bool(switch & 2)
                    key = f"{sample}/{bits}/{method}/{int(presence)}"
                    if missing:
                        key += "/absent"
                    trial = QueryExample(fixture, method=method, presence=presence, no_match=missing)
                    report = trial.compare()
                    validate_report(report)
                    if report["cases"][0]["before"]["verdict"] != "pass":
                        raise ValueError("SQLite sample no longer has a passing reference")
                    identity = canonical(report)
                    if identity not in seen:
                        seen[identity] = len(reports)
                        reports.append(report)
                    index[key] = seen[identity]
    for key, verdict in {
        "same_before/2/first/0": "pass",
        "same_before/2/first/0/absent": "fail",
        "same_before/2/filter/0/absent": "fail",
        "same_before/2/exact/1/absent": "pass",
        "same_before/4/filter/0": "fail",
        "same_before/4/first/0": "fail",
        "same_after/4/first/0": "pass",
        "same_before/4/exact/0": "pass",
        "same_before/4/unkeyed/0": "review",
        "same_before/4/late/0": "fail",
        "same_before/4/companion/0": "pass",
        "same_before/4/companion/1": "fail",
    }.items():
        if reports[index[key]]["verdict"] != verdict:
            raise ValueError("Recheck the SQLite walkthrough")
    return {
        "template": query_template(),
        "sequence": sequence_template(),
        "maxPlan": MAX_PLAN,
        "maxKey": MAX_NEGATIVE_KEY,
        "methods": list(METHODS),
        "index": index,
        "reports": reports,
    }

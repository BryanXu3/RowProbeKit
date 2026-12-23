"""Build the public three-order study from real SQLite captures."""

from __future__ import annotations

from rowprobekit import QueryExample, compare, load
from rowprobekit.wire import validate_report


def _read_runs(events):
    """Keep only the public demonstration's selected positions and response."""
    result = {}
    keys = ["requested", "other_tenant", "other_order"]
    for event in events:
        item = event["result"]
        reply = item.get("data", {}).get("state", item["status"])
        fetch = item["fetch"]
        if reply not in ("open", "closed", "denied") or not fetch["complete"] or fetch["unknown"]:
            raise ValueError("Unexpected reply or unknown rows in the tenant example")
        mark = [reply, sorted(keys.index(key) for key in fetch["keys"])]
        if fetch["count"] != len(mark[1]):
            raise ValueError("Unexpected duplicate reads in the public scenario")
        case, probe = event["case"], event["probe"]
        cells = result.setdefault(case, {})
        if event["attempt"] == 1 and probe not in cells:
            cells[probe] = mark
        elif event["attempt"] != 2 or cells.get(probe) != mark:
            raise ValueError("The two tenant example attempts disagree")
    return result


def tenant_pages(examples):
    plan, edits = load(examples / "tenants.keys.json"), load(examples / "tenants.edits.json")
    # The captions and the three short labels refer only to these public fixture rows.
    rows = plan["records"]
    if (
        list(rows) != ["requested", "other_tenant", "other_order"]
        or [tuple(row[f] for f in ("tenant", "branch", "order_no", "state")) for row in rows.values()]
        != [("A", "E", "X1", "open"), ("B", "E", "X1", "open"), ("B", "W", "X2", "closed")]
        or [edits[key]["state"] for key in rows] != ["closed", "closed", "open"]
        or plan["target"] != "requested"
        or plan["omit"] != ["tenant"]
        or plan["match"] != ["tenant", "branch", "order_no"]
    ):
        raise ValueError("Revisit the example labels and insertion order")
    catalog, traces = {}, {}
    for method, expected in (
        ("first", ["pass", "fail", "pass"]),
        ("filter", ["fail"] * 3),
        ("exact", ["pass"] * 3),
    ):
        example = QueryExample(plan, method=method, edits=edits, no_match=True, presence=True, rotate=True)
        trial = example.trial
        control = trial.capture("reference", example.reference)
        subject = trial.capture("candidate", example.candidate)
        report = compare(trial.contract, control, subject)
        validate_report(report)
        if (
            example.absent_columns != ("branch", "order_no")
            or len(control["events"]) != 60
            or len(subject["events"]) != 60
            or [c["gate"] for c in report["cases"]] != expected
            or report != example.compare()
        ):
            raise ValueError("Review the tenant comparison before regenerating the site")
        key = "tenant-" + method
        catalog[key] = report
        traces[key] = _read_runs(subject["events"])
        reference = _read_runs(control["events"])
        if traces.setdefault("reference", reference) != reference:
            raise ValueError("The tenant examples require the same reference")
    return catalog, traces

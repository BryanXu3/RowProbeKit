"""Capture the narrow A1F to B1F view for the offline workbench."""

import argparse
from collections import Counter
from pathlib import Path

from rowprobekit import canonical, validate_history

from .business import COHORTS, Sample, asset, capture, ensure, teaching_trial
from .study import write_new


def collect(sample, shop):
    templates = []
    groups = {}
    counts = Counter()
    for group in COHORTS:
        selected = []
        for position in range(1, len(sample.cohorts[group]) + 1):
            pair = sample.pair(group, position)
            trial = teaching_trial(pair)
            first, second = (buyer[0] for buyer in pair)
            row = {
                "digest": trial.digest,
                "bills": [[bill["order"], bill["pence"]] for bill in (first, second)],
            }
            ref, cost = capture(trial, "reference", shop, False)
            counts.update(cost)
            for code in ("v01", "v12"):
                log, cost = capture(trial, code, shop, False)
                counts.update(cost)
                # Cold controls, first warm step, then the second, in each of two passes.
                for idx in (0, 3):
                    a, b, path = log["runs"][idx : idx + 3]
                    ensure(path["path"] == ["A1F", "B1F"], "Incorrect order")
                    ensure(path["results"][0] == a["results"][0], "Unexpected first invoice")
                    selected_second = path["results"][1]
                    expected = (a if code == "v01" else b)["results"][0]
                    ensure(selected_second == expected, "Unexpected second invoice")
                reports = trial.assess_both(ref, log)
                fields = {}
                for mode, report in reports.items():
                    validate_history(report)
                    ensure(report["summary"]["before"]["all"]["pass"] == 3, "Invalid application reference")
                    ensure(report["summary"]["after"]["cold"]["pass"] == 2, "Unexpected cold mismatch")
                    # Only the plan digest varies among pairs with the same decisions.
                    del report["plan_sha256"]
                    if report not in templates:
                        templates.append(report)
                    fields[mode] = templates.index(report)
                row[code] = {
                    **fields,
                    "source": selected_second["sources"][0],
                    "pence": selected_second["data"]["pence"],
                    "selects": cost["selects"],
                }
            selected.append(row)
        groups[group] = selected
    return {"groups": groups, "reports": templates, "counts": dict(counts)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--write", type=Path)
    out.add_argument("--check", action="store_true")
    args = parser.parse_args()
    sample = Sample()
    result = collect(sample, sample.open())
    if args.check:
        ensure(canonical(result) == canonical(asset("traces.json")), "Display data changed")
    else:
        write_new(args.write, result)
    print(len(result["reports"]), "unique receipt structures", result["counts"])


if __name__ == "__main__":
    main()

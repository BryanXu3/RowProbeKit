"""Retrospective coverage of the same variants, after seeing the exercise results."""

import argparse
import json

from examples.grants import ALTERNATES, REQUEST
from rowprobekit import check_grants, loads
from rowprobekit.wire import validate_report

from .replay import ROOT, check, reference
from .versions import VARIANTS


def run(literal):
    results = {}
    totals = set()
    for name, fn in sorted(VARIANTS.items()):
        report = check_grants(reference, fn, request=REQUEST, alternates=ALTERNATES, literal_edits=literal)
        validate_report(report)
        check(report["summary"]["transitions"]["unresolved"] == 0, "Incomplete retrospective")
        cases = report["cases"]
        check(all(case["before"]["verdict"] == "pass" for case in cases), "Unexpected reference")
        totals.add(report["summary"]["expected_calls_per_build"])
        results[name] = [
            [case["id"], issue["probe"], issue["code"]]
            for case in cases
            for issue in case["after"]["findings"]
        ]
    check(len(totals) == 1, "Inconsistent call budget")
    calls = totals.pop()
    truth = loads((ROOT / "truth.json").read_bytes())
    return {
        "conditions": calls // 2,
        "recorded_calls": calls * len(results) * 2,
        "flagged": {
            kind: [k for k, r in results.items() if r and truth[k]["kind"] == kind]
            for kind in ("fault", "control")
        },
        "issues": results,
    }


def study():
    return {"standard": run(False), "literal": run(True)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check", action="store_true", help="Compare with the recorded follow-up.")
    args = parser.parse_args()
    data = study()
    if args.check:
        check(data == loads((ROOT / "followup.json").read_bytes()), "Follow-up has changed")
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=True))
    else:
        print("Retrospective only. The original exercise is scored separately.")
        for label, results in data.items():
            print(
                f"{label}: {results['conditions']} conditions. Faults {len(results['flagged']['fault'])}/8, controls flagged {len(results['flagged']['control'])}/2."
            )

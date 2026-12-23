"""One post-exercise teaching fixture, independent of the frozen score."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from examples.grants import REQUEST
from rowprobekit import EXIT, bind_fixture, capture, compare, denied, ok, save_report

from .replay import check, reference
from .versions import VARIANTS

MODES = {"roles-merged": "v10", "reviewer-lost": "v06", "grant-fixed": "v08"}


def fixture():
    requested = {**REQUEST, "active": True, "role": "R1"}
    a = {**requested, "action": "confirm"}
    b = {**requested, "field": "email"}
    rows = {
        "base": {"A": a, "B": b},
        "separate": {"A": a, "B": {**b, "role": "R2"}},
        "complete": {"A": requested, "B": b},
        "withdrawn": {"A": a, "B": b},
    }
    spec = bind_fixture(
        {
            "format": "rowprobekit/v1",
            "name": "role-check",
            "cases": [
                {
                    "id": "grant-review",
                    "tool": "preview",
                    "args": REQUEST,
                    "expect": {"covered": False},
                    "probes": [
                        {"id": "separate", "kind": "invariant"},
                        {"id": "complete", "kind": "responsive", "expect": {"covered": True}},
                        {"id": "withdrawn", "kind": "deny"},
                    ],
                }
            ],
        },
        rows,
    )
    return spec, rows


def evaluate(mode):
    spec, contexts = fixture()
    labels = {}

    def run(version, fn):
        def observe(_case, probe, _tool, request):
            response = fn(deepcopy(contexts[probe]), request, probe != "withdrawn")
            label = "denied" if response is None else "covered" if response["covered"] else "missing"
            by_probe = labels.setdefault(probe, {})
            check(by_probe.setdefault(version, label) == label, "Non-deterministic teaching example")
            return denied() if response is None else ok(response)

        return capture(spec, version, observe)

    doc = compare(spec, run("reference", reference), run(mode, VARIANTS[MODES[mode]]))
    check(doc["cases"][0]["before"]["verdict"] == "pass", "Reference conflicts with written policy")
    # These labels belong to the bundled, synthetic example only. No public
    # report writer receives the raw grant records or a custom free-text field.
    display = {
        probe: {
            "grants": [[row[key] for key in ("role", "field", "action")] for row in rows.values()],
            "expected": labels[probe]["reference"],
            "returned": labels[probe][mode],
        }
        for probe, rows in contexts.items()
    }
    return doc, display


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report, table = evaluate(args.mode)
    if args.out:
        save_report(report, args.out)
    print(json.dumps(table, indent=2))
    print(report["verdict"], report["cases"][0]["after"]["findings"])
    raise SystemExit(EXIT[report["verdict"]])

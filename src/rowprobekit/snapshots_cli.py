"""Compare a private writer export with a separately supplied approval file."""

import json
from pathlib import Path

from .engine import EXIT
from .snapshots import check_allocation_snapshots
from .spec import keys, load, require

GUIDANCE = {
    "SUPPORTED": "The observed batch agrees with an active approval.",
    "ALLOCATION_CONFLICT": "Hold the batch. Check approved shares and the final writer's parts and totals.",
    "NO_COMMON_SNAPSHOT": "Hold the batch. Re-read all lines together and rebuild using one approved edition.",
    "NO_ACTIVE_MATCH": "Hold the batch. Confirm current approval before rebuilding the entire export.",
    "UNKNOWN_EVIDENCE": "Review the original writer evidence. A later read cannot fill this gap.",
    "AMBIGUOUS_EDITION": "Bind a distinguishing revision at the writer before claiming a specific edition.",
}


def add_snapshots(subs):
    parser = subs.add_parser(
        "snapshots",
        help="Check that one approved snapshot covers an entire allocation export.",
        allow_abbrev=False,
    )
    parser.add_argument("policy", type=Path, help="Independent local snapshot policy JSON")
    parser.add_argument("export", type=Path, help="Local JSON from the final writer")
    parser.add_argument("--require-unique", action="store_true", help="Require one identifiable edition")
    parser.add_argument("--json", action="store_true", help="Print the redacted report")


def execute_snapshots(args):
    policy, export = load(args.policy), load(args.export)
    keys(policy, {"format", "snapshots"})
    keys(export, {"format", "outputs"})
    require(
        policy["format"] == "rowprobekit/snapshot-policy-v1"
        and export["format"] == "rowprobekit/snapshot-output-v1",
        "Unexpected snapshot policy or export format",
    )
    report = check_allocation_snapshots(
        snapshots=policy["snapshots"], outputs=export["outputs"], require_unique=args.require_unique
    )
    if args.json:
        print(json.dumps(report, sort_keys=True))
    else:
        print(report["verdict"].upper(), report["reason"])
        print(f"Compatible {report['compatible']}  Eligible {report['eligible']}  (zero-based)")
        for i, check in enumerate(report["candidates"]):
            if check["conflict"] is not None:
                print(f"  Edition {i} conflicts at [row, part] {check['conflict']}")
            if check["codes"]:
                cell = f", cell {check['cell']}" if check["cell"] is not None else ""
                print(f"  Edition {i}: {', '.join(check['codes'])}{cell}")
        if report["gaps"]:
            print(f"  {len(report['gaps'])} gaps, first [row, part] {report['gaps'][0]}")
        print(GUIDANCE[report["reason"]])
    return EXIT[report["verdict"]]

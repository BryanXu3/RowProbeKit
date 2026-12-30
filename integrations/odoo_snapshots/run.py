"""Recompute the writer offline, or reproduce both Sales schedules in new databases."""

import argparse
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_snapshots import audit  # noqa: E402
from integrations.odoo_snapshots.consumer import score  # noqa: E402
from integrations.odoo_snapshots.design import HERE  # noqa: E402


def replay(source, work):
    runs = []
    for direction in ("forward", "reverse"):
        raw = subprocess.check_output(
            [
                sys.executable,
                "-IB",
                HERE / "native.py",
                "--source",
                source,
                "--work",
                work,
                "--direction",
                direction,
            ]
        )
        run = json.loads(raw, object_pairs_hook=audit.unique)
        print(direction, run["calls"], file=sys.stderr)
        runs.append(run)
    return {
        "format": "rowprobekit/odoo-snapshot-reads-v1",
        "odoo": "18.0-20261229",
        "postgres": "17.12",
        "runs": runs,
    }


def save(folder, observations, results):
    audit.check_data(observations, results)
    folder.mkdir()
    for name, data in (("observations", observations), ("results", results)):
        (folder / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    script = "const snapshotEvidence = " + json.dumps(results, separators=(",", ":")) + ";\n"
    (folder / "evidence.js").write_text(script, encoding="utf-8")
    audit.checked(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, help="Trusted extracted Odoo distribution")
    parser.add_argument("--work", type=Path, help="Short directory for disposable local clusters")
    command = parser.add_mutually_exclusive_group(required=True)
    command.add_argument("--check", action="store_true")
    command.add_argument("--out", type=Path, help="New folder for a verified native replay")
    args = parser.parse_args()
    if bool(args.source) != bool(args.work) or (args.out and not args.source):
        parser.error("--source and --work go together. --out requires both.")
    if args.work and not args.work.is_dir():
        parser.error("Expected an existing working directory")
    if args.out and args.out.exists():
        parser.error("Choose a new output directory")
    observations = replay(args.source, args.work) if args.source else audit.read(HERE / "observations.json")
    data = score(observations["runs"])
    if args.out:
        save(args.out, observations, data)
    else:
        audit.same(observations, audit.read(HERE / "observations.json"), "replayed Sales reads")
        audit.same(data, audit.checked(), "recomputed snapshot checks")
    totals = Counter()
    for name, case in data["cases"].items():
        reports = case["reports"]
        totals.update(report["verdict"] for group in reports.values() for report in group.values())
        print(name, case["units"], "units", {key: g["none"]["verdict"] for key, g in reports.items()})
    print("All masks and policies", dict(totals))


if __name__ == "__main__":
    main()

"""Verify the allocation replay offline or repeat the Sales probes in fresh local databases."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_allocations import audit  # noqa: E402
from integrations.odoo_allocations.consumer import score  # noqa: E402
from integrations.odoo_allocations.design import HERE  # noqa: E402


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
        "format": "rowprobekit/odoo-allocation-reads-v1",
        "odoo": "18.0-20261229",
        "postgres": "17.12",
        "runs": runs,
    }


def save(folder, observations, results):
    audit.check_data(observations, results)
    folder.mkdir()
    for name, data in (("observations", observations), ("results", results)):
        (folder / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    script = "const allocationEvidence = " + json.dumps(results, separators=(",", ":")) + ";\n"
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
    observed = replay(args.source, args.work) if args.source else audit.read(HERE / "observations.json")
    data = score(observed["runs"])
    if args.out:
        save(args.out, observed, data)
    else:
        audit.same(observed, audit.read(HERE / "observations.json"), "replayed Sales reads")
        audit.same(data, audit.checked(), "recomputed allocation checks")
    for unit, state in data["prices"].items():
        print(unit, {k: v["report"]["verdict"] for k, v in state["cases"].items()})


if __name__ == "__main__":
    main()

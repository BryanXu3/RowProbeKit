"""Read local Oscar orders and compare the display with actual row and cache deliveries."""

import argparse
import json
from pathlib import Path

from integrations.oscar_orders.business import COHORTS, Sample, ensure
from integrations.oscar_orders.study import write_new

from .case import run_case
from .endpoint import MODES
from .score import LABELS
from .study import ROOT, evaluate, validate


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--check", action="store_true", help="Replay all 112 pair positions")
    action.add_argument("--demo", action="store_true", help="Run just the first equal-amount pair")
    action.add_argument("--write", type=Path, help="Write aggregate results to a new file")
    action.add_argument(
        "--case", choices=MODES, help="Replay one cohort and exit with 0/pass, 1/fail or 3/review"
    )
    parser.add_argument("--group", choices=COHORTS)
    parser.add_argument("--json", action="store_true")
    files = parser.add_mutually_exclusive_group()
    files.add_argument("--out", type=Path, help="New JSON file for --case")
    files.add_argument("--verify", type=Path, help="Reproduce and compare a downloaded --case receipt")
    args = parser.parse_args()
    if not args.case and (args.group or args.out or args.verify or args.json):
        parser.error("--group, --out, --verify and --json require --case")
    sample = Sample()
    if args.case:
        args.group = args.group or "matched"
        try:
            return run_case(args, sample, sample.open())
        except FileExistsError:
            parser.error("Use a new output file")
        except (OSError, ValueError, RuntimeError):
            parser.error("Check receipt, replay inputs, versions and paths")
    result = evaluate(sample, sample.open(), demo=args.demo)
    if args.check:
        saved = json.loads((ROOT / "results.json").read_bytes())
        ensure(validate(saved, sample) == result, "Different read-scope results")
    if args.write:
        write_new(args.write, result)
    print("Matched totals, two attempts per pair. Each column includes the reply check.")
    print("mode     " + "".join(f"{label:>10}" for label in LABELS) + "   SELECT / rows / hits")
    for mode, row in result["groups"]["matched"]["per_pair"].items():
        gates = "".join(f"{row['gates'][key]:>10}" for key in LABELS)
        print(f"{mode:9}{gates}   {row['selects']:>3} / {row['rows']:>4} / {row['hits']:>4}")
    print("All executed groups", json.dumps(result["totals"], sort_keys=True))
    if args.check:
        print("OK · live Oscar reads, cache deliveries and decisions match")


if __name__ == "__main__":
    raise SystemExit(main())

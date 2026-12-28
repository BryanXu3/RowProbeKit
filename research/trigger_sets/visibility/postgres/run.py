"""Inspect saved observations, or repeat them on a new socket-only PostgreSQL 17 cluster."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[3]))

from research.trigger_sets.visibility.postgres.model import settings_grid, verify  # noqa: E402

OUTPUT = HERE / "results.json"


def encode(study):
    meta = {k: v for k, v in study.items() if k != "rows"}
    lines = [json.dumps(r) for r in study["rows"]]
    return json.dumps(meta, indent=2)[:-2] + ',\n  "rows": [\n    ' + ",\n    ".join(lines) + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--postgres-bin", type=Path, help="trusted PostgreSQL 17 binary directory")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="check stored data or compare a live rerun")
    mode.add_argument("--case", nargs=4, metavar=("ISOLATION", "CHANGE", "QUERY", "TRANSACTION"))
    mode.add_argument("--json", action="store_true", help="print the verified observations")
    args = parser.parse_args()
    keys = list(settings_grid())
    if args.case and tuple(args.case) not in keys:
        parser.error("use rc|rr|serial, equal|different|unchanged, reuse|clone|fresh, session|call")
    if args.postgres_bin:
        from research.trigger_sets.visibility.postgres.measure import live

        data = live(args.postgres_bin)
    else:
        data = json.loads(OUTPUT.read_bytes())
    summary = verify(data, json.loads((HERE.parent / "results.json").read_bytes()))
    if args.check:
        expected = json.loads(OUTPUT.read_bytes())
        # Different 17.x patch releases are allowed, observations must match exactly.
        if not args.postgres_bin and encode(data).encode() != OUTPUT.read_bytes():
            raise SystemExit("Noncanonical result file")
        verify(expected, json.loads((HERE.parent / "results.json").read_bytes()))
        if {**data, "server_version": expected["server_version"]} != expected:
            raise SystemExit("PostgreSQL and recorded schedule differ")
    if args.json:
        print(encode(data), end="")
    elif args.case:
        print(json.dumps(data["rows"][keys.index(tuple(args.case))], indent=2))
    else:
        print("Live replay" if args.postgres_bin else "Offline evidence check")
        for item in summary:
            print(json.dumps(item))


if __name__ == "__main__":
    main()

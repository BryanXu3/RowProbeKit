"""Compare a trusted local MCP stdio service with direct Python calls. No network or listener."""

import argparse
import json
import os
from pathlib import Path

from integrations.oscar_orders.business import ensure
from integrations.oscar_orders.study import write_new
from rowprobekit import canonical, load

from .measure import benchmark
from .playback import ROOT, Replay
from .run import compare


def execute(args):
    scope = "matched" if args.benchmark else "demo" if args.demo else "full"
    replay = Replay(scope)
    try:
        if args.benchmark:
            data = benchmark(replay)
            if args.out:
                write_new(args.out, data)
            print(json.dumps(data["summary"], sort_keys=True))
            return
        evidence, timing = compare(replay, scope)
        if args.check:
            saved = load(ROOT / "results.json")
            ensure(canonical(saved) == canonical(evidence), "Transport evidence changed")
        elif args.write:
            write_new(args.write, evidence)
        print(json.dumps(evidence, sort_keys=True))
        print(
            "This run · ms", {k: round(v / 1e6, 3) for k, v in timing.items() if not k.endswith("_calls")}
        )
        print("OK · both transports agree on every reply and read. Seeded test faults are expected.")
    finally:
        replay.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true", help="Reproduce the full cross-process comparison")
    group.add_argument("--demo", action="store_true", help="One matched pair, 48 tool calls")
    group.add_argument("--write", type=Path, help="Save a full comparison to a new JSON file")
    group.add_argument(
        "--benchmark", action="store_true", help="One warmup and six timed matched-cohort rounds"
    )
    parser.add_argument("--out", type=Path, help="New destination for --benchmark measurements")
    args = parser.parse_args()
    if os.name != "posix":
        parser.error("This local worker uses POSIX file permissions")
    if args.out and not args.benchmark:
        parser.error("--out requires --benchmark")
    path = args.out or args.write
    if path and (path.exists() or path.is_symlink()):
        parser.error("Use a new output file")
    try:
        execute(args)
    except (ValueError, OSError, RuntimeError, ExceptionGroup):
        parser.error("Incomplete transport replay. Check SDK, source, trial and evidence.")


if __name__ == "__main__":
    main()

"""Revisit the pinned customer order history in one local Django test process."""

import argparse
import json
from pathlib import Path

from integrations.oscar_orders.business import Sample, ensure
from integrations.oscar_orders.study import write_new
from rowprobekit import canonical, load

from .measure import benchmark
from .study import ROOT, open_store, replay


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    goal = parser.add_mutually_exclusive_group(required=True)
    goal.add_argument(
        "--check", action="store_true", help="Run every page twice, compare with the saved totals"
    )
    goal.add_argument("--write", type=Path, help="New full-run file, totals only")
    goal.add_argument(
        "--demo", action="store_true", help="Two accounts including one that needs a second page"
    )
    goal.add_argument("--benchmark", action="store_true", help="Compare requests with and without checks")
    parser.add_argument("--out", type=Path, help="New file for --benchmark")
    args = parser.parse_args(argv)
    path = args.write or args.out
    if args.out and not args.benchmark:
        parser.error("--out is only available with --benchmark")
    if path and (path.exists() or path.is_symlink()):
        parser.error("Choose a new file")
    try:
        sample = Sample()
        store = open_store(sample)
        result = benchmark(sample, store) if args.benchmark else replay(sample, store, demo=args.demo)
        if args.check:
            ensure(canonical(load(ROOT / "results.json")) == canonical(result), "Saved totals differ")
        if path:
            write_new(path, result)
    except Exception:  # noqa: BLE001 - never include template, account, request or database details.
        parser.error("Local page replay failed. Check the Oscar environment, workload and saved results.")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    if not args.benchmark:
        print(
            "OK · all native pages match the independent ledger. Deliberately stricter policy checks are separate."
        )


if __name__ == "__main__":
    main()

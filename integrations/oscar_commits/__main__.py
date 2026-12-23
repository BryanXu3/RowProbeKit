"""Compare fixed read/commit orders in a new in-memory Django process."""

import argparse
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from rowprobekit import canonical, load

from ..oscar_freshness.service import windows
from ..oscar_orders.business import ensure, freeze_check
from ..oscar_orders.study import write_new
from .database import open_ledger
from .study import ROOT, allocate, evaluate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--write", type=Path)
    group.add_argument("--check", action="store_true", help="Full replay of 2,581 order changes.")
    group.add_argument("--demo", action="store_true", help="Replay one tied and one distinct window.")
    args = parser.parse_args()
    freeze_check()
    entries = windows()
    if args.demo:
        entries = [next(row for row in entries if (row[1] == row[2]) == flag) for flag in (True, False)]
    started = perf_counter()
    ledger = open_ledger(allocate(entries))
    ready = perf_counter()
    result = evaluate(entries, ledger, verbose=not args.demo)
    finished = perf_counter()
    result["versions"] = {name: version(name) for name in ("django-oscar", "Django")}
    if args.check:
        ensure(canonical(result) == canonical(load(ROOT / "results.json")), "Order replay changed")
    elif args.write:
        write_new(args.write, result)
    print("本地查单 · 每格依次列出拿到旧单的人数、其中同额的人数、两轮实际 SELECT")
    print(f"{len(entries)} 个窗口          直接读取          只清除           清除并核对回填")
    labels = ("先填再提交", "先提交再填", "事务回滚", "通知丢失")
    for label, rows in zip(labels, result["cases"].values(), strict=True):
        figures = [f"{row['stale']} / {row['hidden']} / {row['selects']}" for row in rows.values()]
        print(f"{label:<8}   " + "    ".join(figures))
    print(f"Startup {ready - started:.3f} s · replay {finished - ready:.3f} s")


if __name__ == "__main__":
    main()

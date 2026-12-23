"""Create the time windows without copying absolute dates or identifiers."""

import argparse
import hashlib
from collections import Counter
from math import comb
from pathlib import Path

from integrations.oscar_orders.business import asset, ensure, freeze_check
from integrations.oscar_orders.extract import aggregate, encoded, line_items, sample, select

ROOT = Path(__file__).parent


def build(source):
    freeze_check()
    intervals = {}
    sales, stats = aggregate(line_items(source), intervals=intervals)
    ensure(sample(sales, stats.copy()) == asset("sample.json"), "Check the initial selection first")
    people, selected, _ = select(sales, stats)
    amounts = Counter(bills[0] for bills in sales.values())
    windows = [[intervals[name], sales[name][1], sales[name][0]] for name in people if name not in selected]
    return {
        "protocol": hashlib.sha256((ROOT / "PROTOCOL.md").read_bytes()).hexdigest(),
        "population": {
            "buyers": len(people),
            "pairs": comb(len(people), 2),
            "equal_latest_pairs": sum(comb(n, 2) for n in amounts.values()),
            "equal_prior_latest_buyers": sum(bills[0] == bills[1] for bills in sales.values()),
            "excluded_buyers": len(selected),
        },
        "windows": windows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("zip", type=Path)
    out = parser.add_mutually_exclusive_group(required=True)
    out.add_argument("--check", action="store_true")
    out.add_argument("--write", type=Path)
    args = parser.parse_args()
    data = build(args.zip)
    text = encoded(data)
    if args.check:
        ensure(text.encode() == (ROOT / "windows.json").read_bytes(), "Windows differ")
    else:
        with args.write.open("x", encoding="utf-8", newline="\n") as output:
            output.write(text)
    print(data["population"], "held-out", len(data["windows"]))


if __name__ == "__main__":
    main()

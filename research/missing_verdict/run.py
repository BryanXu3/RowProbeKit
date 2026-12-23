"""Reproduce the one-erasure study or run the published plans through HistoryTrial."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(HERE.parent / "minimum_replay"), str(ROOT / "src"), str(ROOT)]


def generate():
    from measure import FOUR, PINS, Ledger, replay, select, setup

    sample, roles, nominal = setup()
    plans, records = select(Ledger(sample.pair("matched", 1)), roles, nominal)
    verified, _ = replay(sample, roles, nominal, plans)
    return {
        "format": "missing-verdict/study-v1",
        "prior_sha256": PINS,
        "four": list(FOUR),
        **roles,
        **records,
        **verified,
    }


def encoded(data):
    return json.dumps(data, indent=2, sort_keys=True) + "\n"


def verify(saved, oscar):
    from erase import require
    from measure import COLD, replay, setup

    sample, roles, nominal = setup()
    require(all(saved.get(key) == value for key, value in roles.items()), "Changed fixture roles")
    paths = {key: tuple(tuple(s) for s in p["paths"][len(COLD) :]) for key, p in saved["plans"].items()}
    require(
        set(paths) == {"nominal", "robust", "lexicographic", "extension", "repeat", "neighbor"},
        "Missing plan",
    )
    verified, queries = replay(sample, roles, nominal, paths, oscar=oscar)
    for key in verified:
        require(encoded(verified[key]) == encoded(saved[key]), f"{key} failed native replay")
    if oscar:
        return {
            "django": version("django"),
            "django_oscar": version("django-oscar"),
            "order_selects": queries,
            "receipts": verified["receipts"],
        }
    return None


def main():
    from erase import read, require

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--check", action="store_true", help="repeat full enumeration, selection and replay")
    modes.add_argument("--json", action="store_true", help="emit the full regenerated report to stdout")
    modes.add_argument("--oscar", action="store_true", help="check optional Oscar event evidence")
    modes.add_argument("--oscar-json", action="store_true", help="emit fresh Oscar evidence")
    args = parser.parse_args()
    if args.check or args.json:
        data = generate()
        if args.json:
            print(encoded(data), end="")
            return
        require(encoded(data).encode("utf-8") == (HERE / "results.json").read_bytes(), "Changed results")
        print("Verified 488,280 canonical traces, search, weighted counts and native replays.")
    else:
        data = read(HERE / "results.json")
        try:
            evidence = verify(data, args.oscar or args.oscar_json)
        except ModuleNotFoundError as exc:
            if exc.name not in {"django", "oscar"}:
                raise
            parser.error("Oscar replay requires the optional integrations/oscar_orders environment")
        if args.oscar_json:
            print(encoded(evidence), end="")
            return
        if args.oscar:
            require(
                encoded(evidence).encode("utf-8") == (HERE / "oscar.json").read_bytes(),
                "Changed Oscar evidence",
            )
            total = sum(sum(group.values()) for group in evidence["order_selects"].values())
            print(f"Matched all local Oscar events across {total:,} order SELECTs.")
    for name in ("nominal", "robust", "lexicographic", "extension", "repeat", "neighbor"):
        row = data["plans"][name]["summary"]
        print(
            f"{name:10} {row['safe_positions']}/{row['calls']} safe positions, "
            f"minimum distance {row['minimum_distance']}, unsafe {row['unsafe_positions']}"
        )


if __name__ == "__main__":
    main()

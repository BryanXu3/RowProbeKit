"""Replay the published winners or reproduce the complete bounded experiment."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT)]


def evaluate():
    from catalog import LOCK, Ledger, enumerate_paths, inputs
    from compare import analyze
    from native import check_short, replay

    sample, roles = inputs()
    pair = sample.pair("matched", 1)
    catalog, paths, steps, known, packed = enumerate_paths(Ledger(pair), roles)
    results = analyze(catalog, paths, steps, known, packed)
    results["inputs_sha256"] = LOCK
    results["short_check"] = check_short(pair, known)
    results["native"] = replay(sample, results["plans"])
    return {"catalog.json": catalog, "matrix.json": paths, "steps.json": steps, "results.json": results}


def verify_replays(results, oscar):
    from catalog import inputs
    from native import replay
    from solver import Matrix, check, load, search

    tables = {
        mode: Matrix.parse(load(HERE / filename))
        for mode, filename in (("path", "matrix.json"), ("step", "steps.json"))
    }
    resolved = {
        "detect": search(tables["path"], "detect").best(),
        "diagnose": search(tables["path"], "diagnose").best(),
        "step": search(tables["step"], "diagnose").best(),
    }
    check(
        json.dumps(resolved, sort_keys=True) == json.dumps(results["plans"], sort_keys=True),
        "Stored plan differs from exact selection",
    )
    sample, _ = inputs()
    fresh = replay(sample, results["plans"], oscar=oscar)
    evidence = {}
    if oscar:
        evidence = {
            "django": version("django"),
            "django_oscar": version("django-oscar"),
            "replays": fresh["replays"],
        }
        fresh = {
            "examples": fresh["examples"],
            "replays": {
                group: {
                    name: {k: v for k, v in row.items() if k != "order_selects"}
                    for name, row in plans.items()
                }
                for group, plans in fresh["replays"].items()
            },
        }
    check(
        json.dumps(fresh, sort_keys=True) == json.dumps(results["native"], sort_keys=True), "Replay differs"
    )
    return evidence


def main():
    from catalog import encoded
    from solver import check, load

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="recompute all four standard-library files")
    action.add_argument("--export", type=Path, help="recompute and write into a new directory")
    action.add_argument("--oscar", action="store_true", help="check the optional local Django Oscar replay")
    action.add_argument("--oscar-json", action="store_true", help="emit optional Oscar evidence to stdout")
    args = parser.parse_args()
    if args.export and (args.export.exists() or args.export.is_symlink()):
        parser.error("--export requires a new directory")
    if args.check or args.export:
        files = evaluate()
        if args.export:
            args.export.mkdir()
        for name, data in files.items():
            content = encoded(name, data).encode("utf-8")
            if args.check:
                check(content == (HERE / name).read_bytes(), f"{name} differs from recomputation")
            else:
                with (args.export / name).open("xb") as out:
                    out.write(content)
        results = files["results.json"]
        print("Recomputed the catalog, both matrices, all comparisons and native replays.")
    else:
        results = load(HERE / "results.json")
        try:
            evidence = verify_replays(results, args.oscar or args.oscar_json)
        except ModuleNotFoundError as exc:
            if not (args.oscar or args.oscar_json) or exc.name not in {"oscar", "django"}:
                raise
            parser.error(
                "Oscar replay requires the optional environment in integrations/oscar_orders/README.md"
            )
        if args.oscar_json:
            print(encoded("oscar.json", evidence), end="")
            return
        if args.oscar:
            check(
                encoded("oscar.json", evidence).encode("utf-8") == (HERE / "oscar.json").read_bytes(),
                "Oscar evidence differs",
            )
            selects = sum(
                r["order_selects"] for plans in evidence["replays"].values() for r in plans.values()
            )
            print(f"Matched every Oscar event across three buyer pairs and {selects:,} order SELECTs.")
        print("Replayed the three winners on three buyer pairs with fresh HistoryTrial sessions.")
    for key, plan in results["plans"].items():
        print(
            f"{key:8}  {plan['calls']} calls, {plan['detected']}/9 detected, "
            f"{plan['separated']}/36 separated ({plan['level']})"
        )
        for path in plan["paths"][8:]:
            print(" " * 10 + " ".join(path))


if __name__ == "__main__":
    main()

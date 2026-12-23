"""A standalone, local integration example with synthetic display records and a pause."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "src")]


def display(version):
    """A fresh display per reset. Two items have the same visible price."""
    from rowprobekit import denied, ok

    first = last = None
    paused = False

    def query(request):
        nonlocal first, last, paused
        item = request["item"]
        if item == "pause":
            paused = True
            return denied()
        first = first or item
        origin = item
        if version == "first_only":
            origin = first
        if version == "resume_previous" and paused and last:
            origin = last
        if version == "swapped":
            origin = {"red": "blue", "blue": "red"}[item]
        last, paused = item, False
        return ok({"price": 10}, sources=None if version == "missing" else [origin])

    return query


def reports():
    from rowprobekit import HistoryTrial

    steps = [
        {"id": item, "request": {"item": item}, "expect": {"price": 10}, "sources": [item]}
        for item in ("red", "blue")
    ]
    steps.append({"id": "pause", "request": {"item": "pause"}, "deny": True})
    trial = HistoryTrial(
        {"format": "rowprobekit/history-plan-v1", "name": "display", "steps": steps, "depth": 3}
    )
    before = trial.capture("reference", lambda: display("reference"))
    groups = {
        "faults": ("first_only", "resume_previous", "swapped"),
        "clean": ("fixed",),
        "gaps": ("missing",),
    }
    for role, versions in groups.items():
        for name in versions:
            after = trial.capture(name, lambda code=name: display(code))
            yield role, trial.assess(before, after)


def main():
    from from_history import convert
    from solver import Matrix, search

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--level", choices=("path", "step"), default="step")
    parser.add_argument(
        "--matrix", action="store_true", help="emit measured input instead of a selected suite"
    )
    args = parser.parse_args()
    data = convert(reports(), args.level)
    result = data if args.matrix else search(Matrix.parse(data), "diagnose").best()
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

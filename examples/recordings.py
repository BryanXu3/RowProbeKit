"""Record one synthetic equipment lookup with the standard library.

python3 -B examples/recordings.py --out log-demo
python3 -B run.py replay log-demo/plan.json log-demo/accepted.json log-demo/candidate.json
python3 -B run.py replay log-demo/plan.json log-demo/accepted.json log-demo/fixed.json
"""

import argparse
import json
import os
from pathlib import Path


def grant(role, warehouse):
    return {
        "role": role,
        "system": "inventory",
        "feature": "checkout",
        "field": "status",
        "action": "read",
        "region": warehouse,
    }


def world(name, rule, east, west, expected, role="clerk"):
    rows = [
        {"record": "west_drill", "warehouse": "west", "device": "drill", "status": west},
        {"record": "east_drill", "warehouse": "east", "device": "drill", "status": east},
    ]
    return {"name": name, "rule": rule, "fixture": {"role": role, "rows": rows}, "expected": expected}


# Reviewed expectations. Only the fixture and query go to the application.
CASE = {
    "name": "east_checkout",
    "query": {"warehouse": "east", "device": "drill"},
    "record": "east_drill",
    "rights": [grant("clerk", "east")],
    "worlds": [
        world("base", "base", "available", "available", {"status": "available"}),
        world("west_loan", "same", "available", "issued", {"status": "available"}),
        world("east_loan", "change", "issued", "available", {"status": "issued"}),
        world("guest", "deny", "available", "available", None, role="guest"),
    ],
}
PLAN = {"suite": "warehouse", "tool": "checkout_status", "cases": [CASE]}

# Local application and its current permissions.
DEFINITION = {"name": "checkout_status", "input": ["warehouse", "device"], "output": ["status"]}
RIGHTS = [grant("clerk", "east")]


def select_rows(build, stock, warehouse, device):
    # The candidate accidentally drops the warehouse predicate.
    return [
        row
        for row in stock
        if row["device"] == device and (build == "candidate" or row["warehouse"] == warehouse)
    ]


def checkout_status(read, role, warehouse, device):
    if grant(role, warehouse) not in RIGHTS:
        return "refuse", None
    rows = read(warehouse, device)
    # Filtering again here hides the extra row from an output-only test.
    item = next(row for row in rows if row["warehouse"] == warehouse)
    return "return", {"status": item["status"]}


def record_call(build, case, condition, attempt, *, observe=True):
    fixture = condition["fixture"]
    picked = [] if observe else None  # [] means observed zero rows. None means no observer.

    def read(warehouse, device):
        rows = select_rows(build, fixture["rows"], warehouse, device)
        if picked is not None:
            picked.extend(row["record"] for row in rows)
        return rows

    result, reply = checkout_status(read, fixture["role"], **case["query"])
    return {
        "case": case["name"],
        "world": condition["name"],
        "round": attempt,
        "result": result,
        "reply": reply,
        "picked": picked,
    }


def record(build):
    calls = [
        record_call(build, case, condition, attempt)
        for attempt in (1, 2)
        for case in PLAN["cases"]
        for condition in case["worlds"]
    ]
    return {"build": build, "definition": DEFINITION, "rights": RIGHTS, "calls": calls}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Save a synthetic plan and three local recordings.")
    parser.add_argument("--out", type=Path, required=True, help="New directory. No overwrite.")
    out = parser.parse_args().out
    os.umask(0o077)
    try:
        out.mkdir(mode=0o700)
        for name in ("plan", "accepted", "candidate", "fixed"):
            with (out / f"{name}.json").open("x", encoding="utf-8") as stream:
                json.dump(PLAN if name == "plan" else record(name), stream, indent=2)
                stream.write("\n")
    except OSError as error:
        parser.error(f"Use a new writable output directory ({error.strerror}).")
    print(f"Saved plan.json, accepted.json, candidate.json and fixed.json in {out}")

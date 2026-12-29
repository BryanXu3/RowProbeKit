"""Replay a local order API. Print aggregate counts only. Run one command per fresh process."""

import argparse
import json
import sys
from importlib.metadata import version
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import ARMS, HERE, configure, require, schedule  # noqa: E402

OUTPUT = HERE / "results.json"


def measure(case=None):
    invoices, jobs = schedule()
    configure(invoices)
    from integrations.drf_orders.replay import replay

    if case is not None:
        endpoint, arm = case
        return {"endpoint": endpoint, "control": arm, "result": replay(arm, jobs[endpoint][arm])}
    return {
        "format": "order-api-sources-v1",
        "django": version("Django"),
        "drf": version("djangorestframework"),
        "passes": 2,
        "buyers": len({row.buyer for row in invoices}),
        "orders": len(invoices),
        "endpoints": {
            endpoint: {arm: replay(arm, queue) for arm, queue in arms.items()}
            for endpoint, arms in jobs.items()
        },
    }


def encode(data):
    return json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--check", action="store_true", help="Compare a fresh replay with the archive")
    action.add_argument("--json", action="store_true", help="Emit a fresh aggregate snapshot")
    action.add_argument("--case", nargs=2, metavar=("ENDPOINT", "CONTROL"), help="Run one combined gate")
    parser.add_argument("--verify", type=Path, help="Compare a downloaded case against --case")
    args = parser.parse_args()
    if args.verify and not args.case:
        parser.error("--verify requires --case")
    if args.case and args.case[1] not in ARMS.get(args.case[0], ()):
        parser.error("Unknown endpoint or control")
    failure = "API replay failed. Check the frozen input, pinned dependencies and a fresh interpreter."
    try:
        data = measure(args.case)
        body = encode(data)
        if args.check:
            failure = "New API observations differ from the archive."
            require(OUTPUT.read_bytes() == body.encode(), "Snapshot mismatch")
        if args.verify:
            from integrations.drf_orders.replay import unique

            failure = "Could not verify the API export."
            require(args.verify.stat().st_size <= 65536, "Unexpected export size")
            saved = json.loads(args.verify.read_bytes(), object_pairs_hook=unique)
            require(encode(saved) == body, "Export mismatch")
    except Exception:  # noqa: BLE001 - never log fixture contents, SQL or renderer exceptions
        print(failure, file=sys.stderr)
        return 2
    if args.case or args.json:
        print(body, end="")
    if args.case:
        totals = data["result"]["checks"]["combined"]["requests"]
        return 1 if totals["fail"] else 3 if totals["review"] else 0
    if not args.json:
        for endpoint, arms in data["endpoints"].items():
            for name, row in arms.items():
                print(endpoint, name, row["checks"]["combined"]["requests"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

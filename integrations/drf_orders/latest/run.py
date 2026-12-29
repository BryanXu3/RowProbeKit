"""Replay paired local GETs with and without cache-origin tracing."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import configure, require, schedule  # noqa: E402
from integrations.drf_orders.run import encode  # noqa: E402

OUTPUT = Path(__file__).with_name("results.json")


def measure(case=None):
    invoices, _ = schedule()
    configure(invoices)
    from django.test import override_settings

    from integrations.drf_orders.latest.native import POLICIES, plan, replay

    offset, jobs = plan(invoices)
    with override_settings(ROOT_URLCONF="integrations.drf_orders.latest.service"):
        if case:
            policy, scenario = case
            return {"policy": policy, "scenario": scenario, "result": replay(policy, jobs[scenario])}
        return {
            "format": "latest-cache-v1",
            "buyers": len(jobs["repeat"]),
            "orders": len(invoices),
            "rotation": offset,
            "matched_buyers": len({j.target.buyer for j in jobs["equal"]}),
            "policies": {
                name: {key: replay(name, cases) for key, cases in jobs.items()} for name in POLICIES
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--case", nargs=2, metavar=("POLICY", "SCENARIO"))
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--json", action="store_true")
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args()
    if args.verify and not args.case:
        parser.error("--verify requires --case")
    try:
        data = measure(args.case)
        body = encode(data)
        if args.check:
            require(OUTPUT.read_bytes() == body.encode(), "Results differ")
        if args.verify:
            from integrations.drf_orders.audit import unique

            require(args.verify.stat().st_size <= 8192, "Export too large")
            require(
                encode(json.loads(args.verify.read_bytes(), object_pairs_hook=unique)) == body, "Mismatch"
            )
    except Exception:  # noqa: BLE001 - keep all row data and SQL local
        print("Cache replay failed. Check the environment, control and evidence.", file=sys.stderr)
        return 2
    if args.check:
        print("Verified paired GETs for 4 policies and 5 cache scenarios.")
        return 0
    print(body, end="")
    if args.case:
        result = data["result"]
        return 1 if result["combined_fail"] else 3 if result["combined_review"] else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

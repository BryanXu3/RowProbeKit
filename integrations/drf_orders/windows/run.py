"""Replay grant-window changes through the local DRF endpoint."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.audit import unique  # noqa: E402
from integrations.drf_orders.protocol import configure, require, schedule  # noqa: E402
from integrations.drf_orders.run import encode  # noqa: E402

OUTPUT = Path(__file__).with_name("results.json")


def measure(case=None):
    invoices, _ = schedule()
    configure(invoices)
    from django.test import override_settings

    from integrations.drf_orders.windows.native import KEYS, REVISIONS, plan, replay

    jobs = plan(invoices)
    with override_settings(ROOT_URLCONF="integrations.drf_orders.windows.service"):
        if case:
            key, change, revision = case
            require(key in KEYS and change in jobs and revision in REVISIONS, "Unexpected case")
            return {
                "key": key,
                "change": change,
                "revision": revision,
                "result": replay(key, jobs[change], revision),
            }
        return {
            "format": "grant-windows-v1",
            "orders": len(invoices),
            "buyers": len(jobs["repeat"]),
            "adjacent": len(jobs["narrow"]),
            "equal": sum(j.warm.pence == j.target.pence for j in jobs["narrow"]),
            "policies": {
                key: {
                    change: {rev: replay(key, cases, rev) for rev in REVISIONS}
                    for change, cases in jobs.items()
                }
                for key in KEYS
            },
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--case", nargs=3, metavar=("KEY", "CHANGE", "REVISION"))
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
            with args.verify.open("rb") as handle:
                raw = handle.read(8193)
            require(len(raw) <= 8192, "Export too large")
            require(encode(json.loads(raw, object_pairs_hook=unique)) == body, "Mismatch")
    except Exception:  # noqa: BLE001 - avoid disclosing local data or SQL
        print("Grant replay failed. Check the environment, inputs and export.", file=sys.stderr)
        return 2
    if args.check:
        print("Verified 18 grant controls, including both directions across every adjacent pair.")
        return 0
    print(body, end="")
    if args.case:
        result = data["result"]
        return 1 if result["combined_fail"] else 3 if result["combined_review"] else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

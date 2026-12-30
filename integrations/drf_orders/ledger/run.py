"""Exercise committed edits and staged grants through a disposable DRF application."""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.drf_orders.protocol import require, schedule, setup_django  # noqa: E402
from integrations.drf_orders.run import encode  # noqa: E402
from rowprobekit import loads  # noqa: E402

OUTPUT = Path(__file__).with_name("results.json")


def measure(case=None):
    invoices, _ = schedule()
    setup_django("integrations.drf_orders.ledger.service")
    from integrations.drf_orders.ledger.fixture import SIGNALS, STRATEGIES, check_reset, plan, seed
    from integrations.drf_orders.ledger.native import replay

    seed(invoices)
    jobs = plan(invoices)
    if case:
        key, change, signal = case
        require(key in STRATEGIES and change in jobs and signal in SIGNALS, "Unknown control")
        data = {"key": key, "change": change, "signal": signal, "result": replay(key, jobs[change], signal)}
    else:
        data = {
            "format": "ledger-edits-v1",
            "orders": len(invoices),
            "buyers": len(jobs["repeat"]),
            "adjacent": len(jobs["append"]),
            "equal": sum(trial.equal_pair for trial in jobs["append"]),
            "policies": {
                key: {
                    event: {signal: replay(key, trials, signal) for signal in SIGNALS}
                    for event, trials in jobs.items()
                }
                for key in STRATEGIES
            },
        }
    check_reset(invoices)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--json", action="store_true")
    mode.add_argument("--case", nargs=3, metavar=("KEY", "CHANGE", "SIGNAL"))
    parser.add_argument("--evidence", choices=("full", "id", "hidden"))
    parser.add_argument("--verify", type=Path)
    parser.add_argument("--equal", action="store_true", help="Score only equal-price appends")
    args = parser.parse_args()
    if (args.verify or args.evidence) and not args.case:
        parser.error("--verify and --evidence require --case")
    if args.equal and (not args.case or args.case[1] != "append"):
        parser.error("--equal requires an append control")
    try:
        data = measure(args.case)
        body = encode(data)
        if args.check:
            require(OUTPUT.read_bytes() == body.encode(), "Different results")
        if args.verify:
            with args.verify.open("rb") as file:
                raw = file.read(8193)
            require(len(raw) <= 8192 and encode(loads(raw)) == body, "Invalid export")
    except Exception:  # noqa: BLE001 - suppress local paths, SQL and unexpected input
        print("Ledger replay failed. Check the environment, frozen input and export.", file=sys.stderr)
        return 2
    if args.check:
        print("Verified all ledger controls with and without tracing on disposable SQLite.")
        return 0
    print(body, end="")
    if args.case:
        prefix = args.evidence or "full"
        result = data["result"]["equal_prices"] if args.equal else data["result"]
        return 1 if result[prefix + "_fail"] else 3 if result[prefix + "_review"] else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

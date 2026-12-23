"""Run from any directory. Python 3.11+ with the standard library suffices."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT / "src"), str(ROOT)]


def main():
    from study import evaluate, verify_example

    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument(
        "--check", action="store_true", help="recompute the full study and check results.json"
    )
    modes.add_argument("--json", action="store_true", help="write a fresh full result to stdout")
    parser.add_argument(
        "--oscar", action="store_true", help="also replay both suites on local Django Oscar"
    )
    parser.add_argument(
        "--equal-count", action="store_true", help="replay the secondary equal-count example"
    )
    args = parser.parse_args()
    if args.json and (args.oscar or args.equal_count):
        parser.error("--json only regenerates results")
    if args.json:
        print(json.dumps(evaluate(), indent=2, sort_keys=True))
        return
    saved = json.loads((HERE / "results.json").read_bytes())
    if args.check:
        fresh = json.loads(json.dumps(evaluate()))
        if fresh != saved:
            raise SystemExit("Recomputed results differ")
        print(
            f"Verified {fresh['packed_suites']} designs and {fresh['matched_swaps']} swaps per buyer pair."
        )
    key = "equal_count" if args.equal_count else "example"
    queries = verify_example(saved, args.oscar, key)
    example = saved[key]
    code = example["version"]
    print(f"Seed {example['seed']}, rotation {example['rotation']}, fixture {code}")
    for arm in example["arms"]:
        caught = [k for k, v in arm["verdicts"].items() if v == "fail"]
        print(f"64 ordered pairs · 82 calls · {code} {arm['verdicts'][code]}")
        print(f"  Detected {len(caught)}/9: {' '.join(caught)}")
        for path, trace in zip(example["paths"], arm["trace"][code], strict=True):
            print("  ", " ".join(arm["suite"][path]))
            for i, event in enumerate(trace, 1):
                if event["expected"] != event["actual"]:
                    print(f"    call {i} expected {event['expected']}, observed {event['actual']}")
    if args.oscar:
        print(f"All events match local Oscar. {queries} order SELECTs across both suites.")


if __name__ == "__main__":
    main()

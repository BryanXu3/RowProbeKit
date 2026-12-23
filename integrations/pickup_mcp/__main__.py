"""Replay the local MCP pickup fixture and optionally export one review."""

import argparse
import asyncio
from pathlib import Path

from rowprobekit import save_review

from .run import CANDIDATES, experiment

# Verdict, calls, same outputs, unknown outputs, eligible row mismatches, refusal row mismatches.
EXPECTED = {
    "control": ("pass", 14, 7, 0, 0, 0),
    "filter": ("fail", 14, 7, 0, 6, 0),
    "late": ("fail", 14, 7, 0, 0, 1),
    "exact_no_text": ("review", 14, 0, 7, 0, 0),
    "filter_no_text": ("fail", 14, 0, 7, 6, 0),
}


def summarize(receipt):
    report = receipt["behavior"]
    summary = report["summary"]
    evidence = summary["evidence"]["after"]
    outputs = list(report["cases"][0]["output_delta"].values())
    return (
        receipt["verdict"],
        summary["candidate_calls"],
        outputs.count("same"),
        outputs.count("unknown"),
        evidence["rows"]["mismatch"],
        evidence["refusal_rows"]["mismatch"],
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Verify the five expected comparisons.")
    parser.add_argument("--out", type=Path, help="New directory for one local release review.")
    parser.add_argument("--build", choices=CANDIDATES, help="Review to export (default: filter).")
    args = parser.parse_args(argv)
    if args.build and not args.out:
        parser.error("--build requires --out")
    reviews = asyncio.run(experiment())
    results = {name: summarize(receipt) for name, receipt in reviews.items()}
    print("candidate       verdict  calls   same  unknown  row_errors  refusal_row_errors")
    for name, (verdict, calls, same, unknown, rows, refusal) in results.items():
        print(f"{name:15} {verdict:7} {calls:6} {same:6} {unknown:8} {rows:11} {refusal:19}")
    if args.check and results != EXPECTED:
        raise SystemExit("The local results differ from the expected comparisons.")
    if args.out:
        try:
            args.out.mkdir(parents=True, exist_ok=False)
            print(save_review(reviews[args.build or "filter"], args.out))
        except (OSError, ValueError) as error:
            parser.error(str(error))


if __name__ == "__main__":
    main()

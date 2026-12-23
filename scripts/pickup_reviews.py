"""Reproduce the five local MCP reviews without saving any private captures."""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from integrations.pickup_mcp.run import experiment  # noqa: E402
from rowprobekit import canonical  # noqa: E402

TARGET = ROOT / "site/pickup-reviews.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Require the bundled receipts to be current")
    args = parser.parse_args()
    reports = asyncio.run(experiment())
    encoded = canonical(reports) + b"\n"
    if args.check:
        if TARGET.read_bytes() != encoded:
            raise SystemExit("Recheck the pickup study. Bundled receipts differ from the SDK replay.")
    else:
        TARGET.write_bytes(encoded)
    print("Pickup MCP ·", " ".join(f"{name}={r['verdict']}" for name, r in reports.items()))


if __name__ == "__main__":
    main()

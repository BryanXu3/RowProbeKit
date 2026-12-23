"""Run the synthetic library comparison locally."""

import argparse
import asyncio
import sys
from importlib.metadata import version
from pathlib import Path

from rowprobekit import EXIT, save_report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True, help="Destination for the comparison report")
    parser.add_argument("--control", action="store_true", help="Run the per-loan implementation twice")
    args = parser.parse_args()
    try:
        from .library import run
    except ImportError as exc:
        if exc.name != "rowprobekit.mcp_sdk" and (exc.name or "").split(".")[0] not in {"mcp", "pydantic"}:
            raise
        print("Install the optional SDK with python -m pip install 'mcp==2.1.1'", file=sys.stderr)
        return 2
    try:
        report = asyncio.run(run(control=args.control))
        index = save_report(report, args.out)
    except (ValueError, OSError):
        print(
            "Cannot run the MCP fixture or write the report. Check the SDK and output path.",
            file=sys.stderr,
        )
        return 2
    case = report["cases"][0]
    print(f"MCP SDK {version('mcp')} | {case['id']} | {case['transition']} | {report['verdict']}")
    for finding in case["after"]["findings"]:
        print(f"  {finding['probe']}  {finding['code']}")
    print(index)
    return EXIT[report["verdict"]]


if __name__ == "__main__":
    sys.exit(main())

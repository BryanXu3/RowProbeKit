"""Re-run the two optional local SDK fixtures for the standalone study.

Both use the bundled synthetic fixtures and the optional MCP SDK.
Only allow-listed structural reports are written. Avoid storing captures.
"""

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from integrations.catalog_mcp.run import experiment  # noqa: E402
from integrations.mcp_sdk.library import run  # noqa: E402
from rowprobekit.wire import validate_report  # noqa: E402


async def main(check):
    summary, contact = await experiment()
    if summary != json.loads((ROOT / "integrations/catalog_mcp/results.json").read_bytes()):
        raise SystemExit("The catalog evidence changed. Recheck controlled variables before rebuilding.")
    data = {
        "renewal": await run(),
        "loan-control": await run(control=True),
        "mask-change": contact["change"],
        "mask-repair": contact["repair"],
        "mask-control": contact["control"],
    }
    for doc in data.values():
        validate_report(doc)
    out = ROOT / "site/mcp-reports.json"
    text = json.dumps(data, indent=2, sort_keys=True) + "\n"
    if check:
        if out.read_text(encoding="utf-8") != text:
            raise SystemExit("Offline SDK results are stale")
        print("The five structural MCP examples match fresh calls.")
    else:
        out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    asyncio.run(main(parser.parse_args().check))

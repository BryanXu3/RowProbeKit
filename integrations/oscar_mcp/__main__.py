"""重放本地 Oscar 金额查询，并与包内的汇总计数逐项核对。"""

import argparse
import asyncio
import sys
from pathlib import Path

from rowprobekit import canonical, load

from .run import experiment

RESULTS = Path(__file__).with_name("results.json")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="实时运行完整的三组核对（默认行为）")
    parser.parse_args(argv)
    try:
        actual = asyncio.run(experiment())
        if canonical(actual) != canonical(load(RESULTS)):
            raise ValueError("实测摘要与包内结果不符")
    except (ValueError, RuntimeError, OSError) as exc:
        print(f"oscar_mcp: {exc}", file=sys.stderr)
        return 2
    print(f"MCP SDK {actual['versions']['mcp']}  协议 {actual['protocol']}  每组第 {actual['pair']} 对")
    print("group     versions  changed  wrong_source  same_reply_wrong_source  missing_source")
    for group, versions in actual["groups"].items():
        changed, wrong, same, missing = (
            sum(row[key] for row in versions.values())
            for key in ("changed", "wrong_source", "same_reply_wrong_source", "missing_source")
        )
        print(f"{group:9} {len(versions):8} {changed:8} {wrong:13} {same:24} {missing:15}")
    counts = actual["totals"]
    print(
        f"MCP  {counts['sessions']} 个会话，{counts['listings']} 次列举，"
        f"{counts['mcp_calls']} 次调用，{counts['mcp_business_calls']} 次业务处理，"
        f"{counts['mcp_selects']} 次 SELECT，{counts['mcp_unavailable']} 次不可用。"
    )
    print(
        f"直接 Python  {counts['direct_calls']} 次调用，{counts['direct_selects']} 次 SELECT，"
        f"{counts['direct_unavailable']} 次不可用。"
    )
    print("两端逐步观测一致，实测摘要与包内结果一致。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

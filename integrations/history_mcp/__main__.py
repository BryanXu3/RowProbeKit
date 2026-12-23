"""通过本地 MCP 重放合成报销查询，对照同步调用与业务预期。"""

import argparse
import asyncio
import sys
from pathlib import Path

from rowprobekit import EXIT, history_findings
from rowprobekit.history_demo import METHODS

from .run import compare_method, experiment

# 每版两轮共 22 条序列、36 次调用。后三列依次为回复不符、来源不符、缺少来源。
EXPECTED = {
    "control": (22, 36, 0, 0, 0),
    "shared": (22, 36, 0, 4, 0),
    "projection": (22, 36, 4, 0, 0),
    "late": (22, 36, 2, 0, 0),
    "repeat": (22, 36, 0, 2, 0),
    "untraced": (22, 36, 0, 0, 4),
    "safe": (22, 36, 0, 0, 0),
}


def _check():
    summary = asyncio.run(experiment())
    fields = ("sessions", "calls", "changed", "wrong_source", "missing_source")
    rows = {name: tuple(counts[k] for k in fields) for name, counts in summary.items()}
    print("method       sessions  calls  changed  wrong_source  missing_source")
    for name, (sessions, calls, changed, wrong, missing) in rows.items():
        print(f"{name:11} {sessions:9} {calls:6} {changed:8} {wrong:13} {missing:15}")
    print(
        f"合计 {sum(r[0] for r in rows.values())} 个会话，{sum(r[1] for r in rows.values())} 次 MCP 调用。"
    )
    if rows != EXPECTED:
        raise ValueError("重放结果与预期不符。")
    return 0


def _candidate(method, out):
    report = asyncio.run(compare_method(method))
    if out:
        from rowprobekit import save_history

        print(save_history(report, out))
    counts = report["summary"]
    calls = counts["before"]["calls"] + counts["after"]["calls"]
    print(f"control → {method}  {report['verdict']}  {calls} 次 MCP 调用，完整报告与同步版一致。")
    findings = history_findings(report)
    if findings:
        first = findings[0]
        print(f"{' → '.join(first['prefix'])}  reply={first['reply']}  origin={first['origin']}")
    return EXIT[report["verdict"]]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="默认检查全部七版的调用次数和预设偏差。")
    parser.add_argument("--method", choices=METHODS, help="仅比较无缓存对照和指定候选。")
    parser.add_argument("--out", type=Path, help="导出单个候选的报告，默认候选为 shared。")
    args = parser.parse_args(argv)
    if args.check and (args.method or args.out):
        parser.error("--check 与单个候选的 --method 或 --out 分开运行")
    try:
        if args.method or args.out:
            return _candidate(args.method or "shared", args.out)
        return _check()
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"history_mcp: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

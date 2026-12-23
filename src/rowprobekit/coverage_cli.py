"""An informational prefix inventory. Never execute a handler or certify a release."""

from __future__ import annotations

import argparse
from contextlib import nullcontext
from pathlib import Path

from .history import HistoryTrial
from .history_coverage import FAMILIES, extend_history, history_coverage
from .history_demo import expense_plan
from .spec import Obj, canonical, freeze, load, require

_LABELS = {
    "reuse": ("Re-read", "原请求再查", "AA"),
    "switch": ("Switch", "换请求", "AB"),
    "repeat": ("Repeat then switch", "连查后切换", "AAB"),
    "return": ("Return", "切换后返回", "ABA"),
    "revoke": ("Read then refuse", "允许后拒绝", "AD"),
    "restore": ("Refuse then read", "拒绝后允许", "DA"),
}


def add_coverage(subs) -> None:
    cmd = subs.add_parser(
        "coverage",
        allow_abbrev=False,
        help="Inspect fresh-start prefixes. Optionally extend a private history plan.",
        description="Count six prefix families. Works on a plan or report. Does not run tests or change a verdict.",
    )
    cmd.add_argument(
        "document", nargs="?", type=Path, help="Private plan or public history.json. Default: expense plan"
    )
    cmd.add_argument("--vary", help="Count only pairs differing at this one request field (plan only)")
    cmd.add_argument("--extend", choices=FAMILIES, help="Preview additions for one family (plan only)")
    cmd.add_argument(
        "--budget", type=int, help="Maximum extra calls per build per pass. Required with --extend"
    )
    cmd.add_argument(
        "--out", type=Path, help="Save the extended PRIVATE plan to a new .json outside any report"
    )
    cmd.add_argument("--lang", choices=("en", "zh"), default="en")
    cmd.add_argument("--json", action="store_true", help="Print only the alias-level inventory")


def _text(info: Obj, zh: bool) -> str:
    def show(path):
        return " → ".join(path) if path else "—"

    lines = [
        f"# {info['suite']} · " + ("从空实例开始的调用顺序" if zh else "Prefixes from a fresh instance"),
        "",
        "A、B 是两种不同的允许请求，D 是应拒绝的请求。只统计从第一步开始的前缀。"
        if zh
        else "A and B are distinct allowed requests. D requires denial. Count prefixes from step one only.",
    ]
    if info["restricted"]:
        lines.append(
            "只看指定字段不同、其余输入相同的请求对。"
            if zh
            else "Restricted to pairs differing only in the chosen field."
        )
    if info["from_report"]:
        lines.append(
            "观测要求同一路径的两版两轮均有足够证据。失败也算已观测。"
            if zh
            else "Observed requires sufficient evidence on the same path in both builds and runs. Failures count."
        )
    else:
        lines.append("计划只列出拟测顺序，尚无观测。" if zh else "A plan lists scheduled tests only.")
    lines += [
        "",
        "| 顺序 | 已安排 / 可能 | 已观测 | 首个未安排 | 首个证据不足 |"
        if zh
        else "| Prefix | Scheduled / possible | Observed | First missing | First incomplete |",
        "| --- | --- | --- | --- | --- |",
    ]
    for name, row in info["families"].items():
        en, cn, pattern = _LABELS[name]
        seen = row["observed"] if info["from_report"] else "—"
        lines.append(
            f"| {cn if zh else en} `{pattern}` | {row['scheduled']} / {row['total']} | {seen} | "
            f"{show(row['missing'])} | {show(row['uncertain'])} |"
        )
    lines += [
        "",
        "请先判断这些组合是否符合业务。缺少一条测试不代表存在错误。"
        if zh
        else "Check that each combination makes business sense. Missing tests do not imply a defect.",
    ]
    if extra := info.get("extension"):
        count, cost = extra["added"], extra["extra_per_pass"]
        lines += [
            "",
            f"新增 {count} 条路径，每版每轮多 {cost} 次，两版两轮最多多 {4 * cost} 次。"
            if zh
            else f"Added {count} sequences. Up to {cost} more calls per build per pass, {4 * cost} across both builds and runs.",
        ]
        if extra["first"]:
            lines.append(("首条新增" if zh else "First added") + f" · `{show(extra['first'])}`")
        if extra["saved"]:
            lines.append(
                "已保存私有计划。请分别重新采集两版，旧日志不能复用。"
                if zh
                else "Private plan saved. Collect fresh logs from both builds before comparison."
            )
        else:
            lines.append("仅预览，未写入计划。" if zh else "Preview only. No plan written.")
    return "\n".join(lines)


def execute_coverage(args: argparse.Namespace, write_private) -> int:
    data = load(args.document) if args.document else expense_plan()
    info = history_coverage(data, vary=args.vary)
    require((args.budget is None) == (args.extend is None), "Use --extend and --budget together")
    require(not args.out or args.extend is not None, "Use --extend to write a new private plan")
    payload = None
    if args.extend:
        require(not info["from_report"], "A public report cannot recreate a private plan")
        trial = HistoryTrial(data)
        new = extend_history(trial, family=args.extend, budget=args.budget, vary=args.vary)
        paths = new.paths[len(trial.paths) :]
        if args.out:
            require(
                args.out.suffix == ".json" and not args.out.is_symlink() and not args.out.exists(),
                "Use a new .json path for the private plan",
            )
            require(bool(paths), "No additions fit this plan and budget. No file written")
            payload = freeze(new.plan) + b"\n"
        info["extension"] = {
            "family": args.extend,
            "budget": args.budget,
            "added": len(paths),
            "extra_per_pass": new.calls_per_pass - trial.calls_per_pass,
            "first": list(paths[0]) if paths else None,
            "new_plan_sha256": new.digest,
            "saved": bool(args.out),
        }
    message = canonical(info).decode("utf-8") if args.json else _text(info, args.lang == "zh")
    with write_private(args.out, payload) if payload else nullcontext():
        print(message)
    return 0

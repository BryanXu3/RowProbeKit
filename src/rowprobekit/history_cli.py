"""Built-in sequence exercise and private log replay. Files are data, never executed."""

from __future__ import annotations

import argparse
import hashlib
from contextlib import nullcontext
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path

from .engine import EXIT
from .history import HistoryTrial
from .history_demo import METHODS, expense_factory, expense_plan
from .history_output import history_summary, save_history
from .isolate import Reproduction, isolate_history
from .lookup_sequence import LookupSequence
from .spec import LIMIT, canonical, freeze, load, loads, require
from .triggers import TriggerSets, trigger_sets


def add_history(subs) -> None:
    cmd = subs.add_parser(
        "history",
        allow_abbrev=False,
        help="Check isolated reads and sequences on fresh instances.",
        description="Run the expense exercise, change SQLite fixture values with --keys, or rescore PLAN BEFORE AFTER.",
    )
    cmd.add_argument("inputs", nargs="*", type=Path, metavar="FILE")
    cmd.add_argument("--method", choices=METHODS, help="Sample candidate (default shared)")
    cmd.add_argument("--keys", type=Path, help="Run the three-dataset SQLite check on a keys-v1 fixture")
    cmd.add_argument(
        "--prime", help="With --keys, choose the preceding record. Default prefers a same-value collision."
    )
    cmd.add_argument("--edits", type=Path, help="With --keys, supply one replacement per record as JSON")
    choose = cmd.add_mutually_exclusive_group()
    choose.add_argument("--depth", type=int, help="All ordered sequences up to this length")
    choose.add_argument(
        "--path", action="append", nargs="+", help="Add a sequence of 2–8 expense aliases. Repeatable."
    )
    cmd.add_argument(
        "--outputs-only", action="store_true", help="Ignore logical origins. This weakens the check."
    )
    cmd.add_argument(
        "--shrink",
        action="store_true",
        help="For one --path, retry ordered subsets. Only --test uses a confirmed shorter sequence. The report stays complete.",
    )
    cmd.add_argument(
        "--triggers",
        action="store_true",
        help="For one expense --path, enumerate minimal reproductions. --json prints the search, "
        "--out keeps the full receipt. --test retains the original plan and adds all minima after a complete search.",
    )
    cmd.add_argument(
        "--max-sequences",
        type=int,
        metavar="N",
        help="With --triggers, try up to N distinct endpoint sequences per sweep (1–128).",
    )
    cmd.add_argument("--expect-plan", metavar="SHA256", help="Require this exact canonical plan digest")
    cmd.add_argument(
        "--verify", type=Path, help="Require this stored history.json to match a fresh evaluation"
    )
    lock = cmd.add_mutually_exclusive_group()
    lock.add_argument(
        "--write-lock",
        type=Path,
        help="Record exact private input bytes and report digest in a new private .json manifest",
    )
    lock.add_argument(
        "--expect-lock",
        type=Path,
        help="Require exact private input bytes and report to match a separately trusted manifest",
    )
    cmd.add_argument("--test", type=Path, help="Write a new editable test (.py) outside the report")
    cmd.add_argument("--lang", choices=("en", "zh"), default="en")
    cmd.add_argument("--out", type=Path, help="New or empty directory for a redacted offline receipt")
    cmd.add_argument("--json", action="store_true", help="Print the redacted JSON report only")


@dataclass(frozen=True)
class HistoryExample:
    trial: HistoryTrial
    method: str
    outputs_only: bool = False

    def test_script(self) -> str:
        require(self.method in METHODS and type(self.outputs_only) is bool, "Unknown history example")
        template = (
            files("rowprobekit").joinpath("templates", "starter_history.py.txt").read_text(encoding="utf-8")
        )
        return (
            template.replace("@@METHOD@@", f'"{self.method}"')
            .replace("@@OUTPUTS_ONLY@@", str(self.outputs_only))
            .replace("@@PLAN@@", repr(freeze(self.trial.plan).decode("utf-8")))
        )


def _explain_search(result: Reproduction, zh: bool) -> str:
    if result.replay is None:
        notes = {
            "no_failure": ("No discrepancy on this sequence.", "这条路径没有确定的错误。"),
            "incomplete": ("Evidence was incomplete or inconsistent.", "证据不全或两轮结果不一致。"),
            "limit": ("The derived plan exceeds the replay budget.", "派生计划超出重放预算。"),
            "interrupted": ("A replay was interrupted.", "复现过程中断。"),
            "changed": ("The discrepancy did not repeat.", "独立重跑没有复现相同的异常。"),
        }
        return notes[result.reason][zh] + (" 保留完整计划。" if zh else " Keeping the full plan.")
    compact = " → ".join(result.sequence)
    headline = f"独立复现 · {compact}" if zh else f"Reproduced · {compact}"
    stats = (
        f"原路径 {len(result.path)} 步，保留 {len(result.sequence)} 步。核对 {result.tested} 个有序子序列，"
        f"含原计划与独立确认共调用两版 {result.calls} 次。"
        if zh
        else f"Kept {len(result.sequence)} of {len(result.path)} calls. Checked {result.tested} ordered subsequences. "
        f"Both builds made {result.calls} calls including the original plan and confirmation."
    )
    caveat = (
        "报告保留原计划。精简测试只覆盖复现范围。"
        if zh
        else "The report keeps the original plan. The focused test covers the reproduction only."
    )
    if result.unresolved:
        caveat += (
            f" 有 {result.unresolved} 条更短子序列证据不足。"
            if zh
            else f" {result.unresolved} shorter sequences were inconclusive."
        )
    return "\n" + headline + "\n" + stats + "\n" + caveat


def _explain_triggers(search: TriggerSets, zh: bool, test: bool) -> str:
    join = " → ".join
    notes = {
        "complete": ("Search complete.", "已核完固定终点的所有不同子序列。"),
        "no_failure": ("No stable discrepancy on this path.", "所选路径没有稳定的差异。"),
        "incomplete": ("Some evidence is missing or unstable.", "有证据缺失或结果不稳定。"),
        "limit": ("The projected plan exceeds the replay limit.", "派生计划超出重放限制。"),
        "interrupted": ("A replay was interrupted.", "重放中断。"),
        "changed": ("The original discrepancy did not repeat.", "原始差异没有复现。"),
        "budget": ("Sequence budget reached.", "已到子序列试验上限。"),
    }
    lines = [notes[search.reason][zh]]
    if search.prefix:
        lines.append(("固定终点 · " if zh else "Target prefix · ") + join(search.prefix))
    if search.total:
        lines.append(
            f"已核对 {search.tested}/{search.total} 条，不确定 {search.unknown} 条。"
            if zh
            else f"Checked {search.tested}/{search.total} sequences. Inconclusive: {search.unknown}."
        )
    if search.calls is not None:
        lines.append(
            f"两版共调用 {search.calls} 次，包含原计划和重放。"
            if zh
            else f"{search.calls} calls across both builds, including the original plan and replays."
        )
    for path in search.minimal:
        if path in search.shortest:
            label = "最短复现" if zh else "Shortest"
        else:
            label = "极小复现" if zh else "Minimal"
        lines.append(f"{label} · {join(path)}")
    if search.required is not None:
        aliases = ", ".join(search.required) or ("无" if zh else "none")
        lines.append(
            ("共同前置请求（计次数，不计顺序） · " if zh else "Shared earlier calls (with multiplicity) · ")
            + aliases
        )
    elif search.total:
        lines.append("证据不足，不能断定哪些请求必需。" if zh else "The required calls are unresolved.")
    if test:
        if search.complete:
            lines.append(
                "测试保留原计划，并补齐全部极小复现路径。"
                if zh
                else "The test keeps the original plan and includes all minimal reproductions."
            )
        else:
            lines.append("测试保留原计划。" if zh else "The test keeps the original plan.")
    return "\n" + "\n".join(lines)


def _read_input(path: Path, hashes: dict, role: str):
    # Evaluate and fingerprint the same read. Retain no path or private label.
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    data = loads(raw)
    hashes[role] = hashlib.sha256(raw).hexdigest()
    return data


def _check_private_destination(path: Path, output: Path | None, kind: str) -> None:
    """Keep private artifacts out of both new and previously generated receipts."""
    target = path.resolve()
    message = f"Keep the {kind} outside the report directory"
    if output:
        require(not target.is_relative_to(output.resolve()), message)
        # An empty output directory may also have a case-insensitive alias.
        if output.is_dir() and target.parent.is_dir():
            require(not target.parent.samefile(output), message)
    for parent in target.parents:
        if (parent / "history.json").is_file():
            # A single copied receipt can live beside an unrelated site's index.html.
            companions = ("index.html", "junit.xml", "summary.md")
            require(sum((parent / name).is_file() for name in companions) < 2, message)


def execute_history(args: argparse.Namespace, write_test, write_private) -> int:
    result = None
    search = None
    require(args.triggers or args.max_sequences is None, "Use --max-sequences with --triggers")
    if args.triggers:
        require(
            not args.shrink
            and not args.inputs
            and not args.keys
            and args.path is not None
            and len(args.path) == 1,
            "Use --triggers with exactly one expense --path and without --shrink",
        )
    hashes = {"format": "rowprobekit/history-inputs-v1"}
    if args.expect_lock or args.write_lock:
        require(len(args.inputs) == 3, "An input lock requires PLAN BEFORE AFTER")
    if args.write_lock:
        path = args.write_lock
        require(
            path.suffix == ".json" and not path.exists() and not path.is_symlink(),
            "Use a new .json path for the private input lock",
        )
    if args.shrink:
        require(
            not args.inputs and not args.keys and args.path is not None and len(args.path) == 1,
            "Use --shrink with exactly one expense --path",
        )
        require(not args.json or args.test is not None, "Use --test to keep the reproduction with --json")
    if args.out:
        require(
            not args.out.is_symlink()
            and (not args.out.exists() or args.out.is_dir() and not any(args.out.iterdir())),
            "Use a new or empty history report directory",
        )
    if args.test:
        _check_private_destination(args.test, args.out, "test file")
    if args.write_lock:
        _check_private_destination(args.write_lock, args.out, "input lock")
    example = None
    if args.keys:
        require(
            not args.inputs and args.depth is None and args.path is None and not args.outputs_only,
            "The SQLite exercise has its own sequences and reply-only expectations",
        )
        example = LookupSequence(
            load(args.keys),
            prime=args.prime,
            edits=load(args.edits) if args.edits else None,
            method=args.method or "shared",
        )
        trial = example.trial
    elif args.prime is not None or args.edits is not None:
        require(False, "Use --keys with --prime or --edits")
    elif args.inputs:
        require(len(args.inputs) == 3, "Expected a history plan and two private history logs")
        require(
            all(v is None for v in (args.method, args.path, args.depth, args.test)),
            "Expense example options cannot be applied to private history logs",
        )
        trial = HistoryTrial(_read_input(args.inputs[0], hashes, "plan_sha256"))
    else:
        plan = expense_plan()
        if args.depth is not None:
            del plan["paths"]
            plan["depth"] = args.depth
        if args.path:
            plan["paths"] = args.path
        trial = HistoryTrial(plan)
        example = HistoryExample(trial, args.method or "shared", args.outputs_only)
    if args.expect_plan is not None:
        require(args.expect_plan == trial.digest, "Unexpected history plan digest")
    if args.triggers:
        search = trigger_sets(
            trial,
            args.path[0],
            expense_factory("control"),
            expense_factory(example.method),
            before="control",
            after=example.method,
            outputs_only=args.outputs_only,
            max_sequences=128 if args.max_sequences is None else args.max_sequences,
        )
        report = search.report
        if args.test and search.complete:
            example = HistoryExample(search.regression_trial(trial), example.method, args.outputs_only)
    elif args.shrink:
        result = isolate_history(
            trial,
            args.path[0],
            expense_factory("control"),
            expense_factory(example.method),
            before="control",
            after=example.method,
            outputs_only=args.outputs_only,
        )
        report = result.report
        if result.replay is not None:
            example = HistoryExample(result.focused_trial(trial), example.method, args.outputs_only)
    elif isinstance(example, LookupSequence):
        report = example.compare()
    elif example:
        report = trial.compare(
            expense_factory("control"),
            expense_factory(example.method),
            before="control",
            after=example.method,
            outputs_only=args.outputs_only,
        )
    else:
        before = _read_input(args.inputs[1], hashes, "before_sha256")
        after = _read_input(args.inputs[2], hashes, "after_sha256")
        report = trial.assess(before, after, outputs_only=args.outputs_only)
        hashes["report_sha256"] = hashlib.sha256(canonical(report)).hexdigest()
        if args.expect_lock:
            require(
                canonical(load(args.expect_lock)) == canonical(hashes),
                "Private inputs or report differ from the expected lock",
            )
    if args.verify:
        require(
            canonical(load(args.verify)) == canonical(report),
            "Stored history report differs from evaluation",
        )
    artifact = nullcontext()
    if args.write_lock:
        artifact = write_private(args.write_lock, canonical(hashes) + b"\n")
    elif args.test:
        artifact = write_test(args.test, example)
    with artifact:
        if args.out:
            save_history(report, args.out)
    if args.json:
        print(canonical(search.to_dict() if search is not None else report).decode("utf-8"))
    else:
        if args.write_lock:
            print(
                "已记录私有输入和报告的摘要，请单独保管核对文件。"
                if args.lang == "zh"
                else "Private input lock saved. Keep it separate from reports."
            )
        if args.expect_lock:
            print(
                "三份输入逐字节摘要及报告摘要均符合记录。"
                if args.lang == "zh"
                else "Input byte digests and report digest match the lock."
            )
        if args.verify:
            print(
                "复算结果与保存的报告一致。"
                if args.lang == "zh"
                else "Stored report matches this evaluation."
            )
        print(history_summary(report, zh=args.lang == "zh"), end="")
        if result is not None:
            print(_explain_search(result, args.lang == "zh"))
        if search is not None:
            print(_explain_triggers(search, args.lang == "zh", args.test is not None))
    return EXIT[report["verdict"]]

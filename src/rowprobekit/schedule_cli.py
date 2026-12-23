"""Plan local read sequences without executing any client, code or database call."""

from __future__ import annotations

import argparse
import json
from contextlib import nullcontext
from pathlib import Path

from .history import HistoryTrial
from .history_demo import expense_plan
from .history_spec import MAX_CALLS, MAX_LENGTH, MAX_PATHS, MAX_PLAN_BYTES
from .schedule import schedule_history
from .spec import Obj, canonical, freeze, load, require, valid_id


def _reserve_paths(base: HistoryTrial, paths: list[list[str]], budget: int) -> HistoryTrial:
    """Charge only new, exact reproductions before considering optional paths."""
    require(type(paths) is list, "Expected a list of required paths")
    result = base.plan
    known = {step["id"] for step in result["steps"]}
    seen = set(base.paths)
    remaining = budget - base.calls_per_pass
    additions = []
    for path in paths:
        require(type(path) is list and 2 <= len(path) <= MAX_LENGTH, "Required paths need 2 to 8 steps")
        require(all(valid_id(x) and x in known for x in path), "Unknown or invalid required step alias")
        word = tuple(path)
        if word in seen:
            continue
        require(len(seen) < MAX_PATHS, "Required paths exceed the 2048-path limit including singles")
        require(len(word) <= remaining, "Budget must cover all existing and required paths")
        seen.add(word)
        additions.append(list(word))
        remaining -= len(word)
    if not additions:
        return base
    result.pop("depth", None)
    result["paths"] = [list(path) for path in base.paths[len(known) :]] + additions
    require(len(canonical(result)) <= MAX_PLAN_BYTES, "Required paths exceed the 256 KiB plan limit")
    return HistoryTrial(result)


def extend_schedule(plan: Obj, *, budget: int, required_paths: list[list[str]] | None = None) -> Obj:
    """Keep current paths, append required paths in order, then spend any remaining calls.

    Required paths must fit in full, even if a longer path has the same prefix.
    Each distinct path counts once. Budget is total calls per pass.
    """
    base = HistoryTrial(plan)
    require(
        type(budget) is int and base.calls_per_pass <= budget <= MAX_CALLS,
        "Budget must cover all existing paths and be at most 6144. Use --replace only to start over",
    )
    if required_paths is not None:
        base = _reserve_paths(base, required_paths, budget)
    extra = budget - base.calls_per_pass
    if extra < 2 or len(base.paths) >= MAX_PATHS:
        return base.plan
    result = base.plan
    n = len(result["steps"])
    if len(base.paths) == n:
        proposed = schedule_history(result, budget=budget)
        return proposed if proposed.get("paths") else base.plan
    result.pop("depth", None)
    paths = result["paths"] = [list(path) for path in base.paths[n:]]
    room = MAX_PLAN_BYTES - len(canonical(result))
    if room <= 0:
        return base.plan
    prefixes = {word[:end] for word in base.paths[n:] for end in range(2, len(word) + 1)}
    proposals = schedule_history(base.plan, budget=budget).get("paths", [])

    def append(word):
        nonlocal extra, room
        key = tuple(word)
        if key in prefixes or len(word) > extra or n + len(paths) >= MAX_PATHS:
            return
        size = len(canonical(word)) + 1
        if size > room:
            return
        paths.append(word)
        prefixes.update(key[:end] for end in range(2, len(key) + 1))
        extra -= len(key)
        room -= size

    for word in proposals:
        append(word)
    # A complete new design may only offer four-step plans, even with just two
    # or three calls left after carrying over existing reproductions. Use their
    # fitting prefixes, then untested two-step changes before exact repeats.
    if extra >= 2 and room > 0:
        for width in (3, 2):
            for word in proposals:
                if len(word) > width:
                    append(word[:width])
        names = [s["id"] for s in result["steps"]]
        for a in names:
            for b in names:
                if b != a:
                    append([a, b])
        for a in names:
            append([a, a])
    return result if len(paths) + n > len(base.paths) else base.plan


def _budget(text):
    try:
        return int(text)
    except ValueError:
        raise argparse.ArgumentTypeError("Use an integer call budget") from None


def _language(text):
    if text not in ("zh", "en"):
        raise argparse.ArgumentTypeError("Choose zh or en")
    return text


def add_schedule(subs) -> None:
    cmd = subs.add_parser(
        "schedule",
        allow_abbrev=False,
        help="Keep earlier regression paths and add short sequences under a total budget.",
    )
    cmd.add_argument(
        "plan", nargs="?", type=Path, help="Private history plan. Defaults to expense example."
    )
    cmd.add_argument(
        "--budget",
        type=_budget,
        required=True,
        help="Total calls per build per pass, including single reads.",
    )
    cmd.add_argument("--replace", action="store_true", help="Rebuild the multi-step list from scratch.")
    cmd.add_argument(
        "--require-path",
        action="append",
        nargs="+",
        metavar="STEP",
        help="Keep an exact sequence of 2 to 8 step aliases before adding optional paths. Repeat for more.",
    )
    cmd.add_argument("--out", type=Path, help="Write a new private plan. Does not overwrite.")
    cmd.add_argument(
        "--json", action="store_true", help="Public path aliases and counts, without input values."
    )
    cmd.add_argument("--lang", type=_language, metavar="{zh,en}", default="en")


def execute_schedule(args: argparse.Namespace, write_private) -> int:
    plan = load(args.plan) if args.plan else expense_plan()
    current = HistoryTrial(plan)
    if args.replace and not args.require_path:
        result = schedule_history(plan, budget=args.budget)
    else:
        start = schedule_history(plan, budget=len(plan["steps"])) if args.replace else plan
        result = extend_schedule(start, budget=args.budget, required_paths=args.require_path)
    trial = HistoryTrial(result)
    original = set(current.paths)
    chosen = set(trial.paths)
    added = [list(p) for p in trial.paths if p not in original]
    removed = [list(p) for p in current.paths if p not in chosen]
    summary = {
        "budget": args.budget,
        "calls_per_pass": trial.calls_per_pass,
        "before_per_pass": current.calls_per_pass,
        "total_two_versions_two_passes": 4 * trial.calls_per_pass,
        "single_steps": len(plan["steps"]),
        "paths": len(trial.paths),
        "added": added,
        "removed": removed,
        "saved": bool(args.out),
    }
    if args.require_path:
        summary["required"] = list(dict.fromkeys(map(tuple, args.require_path)))
    if args.out:
        require(
            args.out.suffix == ".json" and not args.out.is_symlink() and not args.out.exists(),
            "Use a new .json path for the private plan",
        )
    with write_private(args.out, freeze(trial.plan) + b"\n") if args.out else nullcontext():
        if args.json:
            print(json.dumps(summary, sort_keys=True))
        else:
            zh = args.lang == "zh"
            print(
                (
                    "每版每轮 {calls_per_pass} 次（预算 {budget}），含 {single_steps} 个单步。"
                    "两版各两轮共计划 {total_two_versions_two_passes} 次。"
                    if zh
                    else "{calls_per_pass} calls per build per pass (budget {budget}), including {single_steps} singles. "
                    "{total_two_versions_two_passes} planned calls across two builds and two passes."
                ).format(**summary)
            )
            if args.require_path:
                count = len(summary["required"])
                label = "path" if count == 1 else "paths"
                print(f"已按要求保留 {count} 条完整路径。" if zh else f"Kept {count} required {label}.")
            for label, rows in (("+", added), ("-", removed)):
                for path in rows:
                    print(label, " → ".join(path))
            if args.out:
                print(
                    "已另存私有计划。检查这些顺序是否符合业务，再重新采集。"
                    if zh
                    else "Saved a new private plan. Check the paths for feasibility before collecting fresh logs."
                )
            else:
                print(
                    "仅预览，没有执行查询或写文件。"
                    if zh
                    else "Preview only. No queries run or files written."
                )
    return 0

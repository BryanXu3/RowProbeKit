"""Replay one ledger pair against a local Oscar shop and share only the public receipt."""

import argparse
import sys
from pathlib import Path

import rowprobekit as kit

from .business import CODES, COHORTS, Sample, capture, ensure, teaching_trial
from .plans import BUDGETS, planned
from .regression import ARMS, retained
from .study import handcheck, plan_for

BUDGET_NAMES = tuple(map(str, BUDGETS))


def _parser():
    parser = argparse.ArgumentParser(
        prog="python3 -B -m integrations.oscar_orders",
        allow_abbrev=False,
        description="Run one local Oscar comparison. 默认演示同额组中回复相同、来源不同的情况。",
        epilog="Exit 0 pass, 1 fail, 2 input or runtime error, 3 review.",
    )
    parser.add_argument(
        "--group", choices=COHORTS, default="matched", help="Sample group (default matched)"
    )
    parser.add_argument("--pair", type=int, default=1, help="One-based pair in this group (default 1)")
    parser.add_argument("--code", choices=CODES, default="v10", help="Local candidate (default v10)")
    parser.add_argument(
        "--strategy",
        choices=("primary", "reset", "manual", "focused", *BUDGET_NAMES, *ARMS),
        default="primary",
        help="Primary paths (default), reset each step, manual paths, two latest reads (focused), a per-pass budget, or extend the original plan (extended/pinned).",
    )
    parser.add_argument("--lang", choices=("zh", "en"), default="zh", help="Console language (default zh)")
    parser.add_argument(
        "--outputs-only",
        action="store_true",
        help="Use only replies and refusals for the exit code and saved report. 仅按回复和拒绝判定。",
    )
    parser.add_argument(
        "--require-path",
        nargs="+",
        action="append",
        metavar="STEP",
        help="Append an exact 2–8 step sequence using this plan's aliases, e.g. A2F B1F. Repeatable.",
    )
    parser.add_argument("--out", type=Path, help="New or empty directory for a redacted offline report.")
    return parser


def _check_output(path):
    if path.is_symlink() or (path.exists() and (not path.is_dir() or any(path.iterdir()))):
        raise FileExistsError


def _compare(sample, args):
    pair = sample.pair(args.group, args.pair)
    if args.strategy == "focused":
        trial = teaching_trial(pair)
    elif args.strategy in ARMS:
        trial = retained(pair, args.strategy)
    elif args.strategy in BUDGET_NAMES:
        trial = planned(pair, args.strategy)
    else:
        trial = plan_for(pair, args.strategy)
    if args.require_path:
        additions = set(map(tuple, args.require_path)).difference(trial.paths)
        budget = trial.calls_per_pass + sum(map(len, additions))
        trial = kit.HistoryTrial(
            kit.extend_schedule(trial.plan, budget=budget, required_paths=args.require_path)
        )
    reset = args.strategy == "reset"
    shop = sample.open()
    before, control = capture(trial, "reference", shop, reset)
    reference, _ = handcheck(pair, before)
    ensure(reference == {"full": "pass", "reply": "pass"}, "Unverified reference")
    after, candidate = capture(trial, args.code, shop, reset)
    reports = trial.assess_both(before, after)
    expected, _ = handcheck(pair, after)
    ensure({mode: report["verdict"] for mode, report in reports.items()} == expected, "Verdicts disagree")
    return reports, control, candidate


def _first_issue(full, zh):
    findings = kit.history_findings(full)
    if not findings:
        return ""
    # The receipt ranks findings by severity and length. Show the first in actual call order.
    issue = min(findings, key=lambda f: (f["attempt"], f["path_index"], len(f["prefix"])))
    path = " → ".join(issue["prefix"])
    if issue["origin"] == "missing":
        reason = "缺少来源证据" if zh else "Missing origin evidence"
    elif issue["status"] == "review":
        reason = "回复证据不全" if zh else "Incomplete reply evidence"
    elif issue["reply"] == "match":
        reason = "回复一致，记录来源不符" if zh else "Reply matched, record origin differed"
    else:
        reason = "回复不符" if zh else "Reply differed"
    if zh:
        return f"含来源检查的首条异常路径 · {path} · {reason}\nA/B 表示两方，1/2 表示最新或上一笔，F/D 表示允许或拒绝。"
    return (
        f"First flagged sequence including origins · {path} · {reason}\n"
        "A/B mark the two parties, 1/2 the latest or previous record, F/D an allowed or denied read."
    )


def _summary(args, reports, control, candidate):
    zh = args.lang == "zh"
    reply, full = (reports[mode]["verdict"].upper() for mode in ("reply", "full"))
    label = args.strategy
    if args.require_path:
        label += " + 必测路径" if zh else " + required paths"
    builds = f"{label} · reference → {args.code}"
    if zh:
        lines = [
            f"本地 Oscar · {args.group} 第 {args.pair} 对 · {builds}",
            f"参考版调用 {control['calls']} 次，执行 {control['selects']} 次 SELECT。"
            f"候选版调用 {candidate['calls']} 次，执行 {candidate['selects']} 次 SELECT。",
            f"同一批调用 · 只看回复 {reply} · 核对回复和来源 {full}",
        ]
        verdict = (
            f"最终判定 {reply} · 只看回复" if args.outputs_only else f"最终判定 {full} · 核对回复和来源"
        )
    else:
        lines = [
            f"Local Oscar · {args.group} pair {args.pair} · {builds}",
            f"Reference {control['calls']} calls, {control['selects']} SELECTs · "
            f"Candidate {candidate['calls']} calls, {candidate['selects']} SELECTs",
            f"Same observations · Replies only {reply} · Replies and origins {full}",
        ]
        verdict = (
            f"Final verdict {reply} · Replies only"
            if args.outputs_only
            else f"Final verdict {full} · Replies and origins"
        )
    issue = _first_issue(reports["full"], zh)
    if issue:
        lines.append(issue)
    lines.append(verdict)
    if args.out:
        lines.append(
            "离线报告已保存，请打开输出目录中的 index.html。"
            if zh
            else "Open index.html in the output directory."
        )
    return "\n".join(lines)


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    zh = args.lang == "zh"
    try:
        if args.out:
            _check_output(args.out)
        sample = Sample()
        limit = len(sample.cohorts[args.group])
        if not 1 <= args.pair <= limit:
            message = (
                f"{args.group} 组的 --pair 范围为 1 到 {limit}。"
                if zh
                else f"Choose --pair from 1 to {limit} for {args.group}."
            )
            print(message, file=sys.stderr)
            return 2
        reports, control, candidate = _compare(sample, args)
        report = reports["reply" if args.outputs_only else "full"]
        summary = _summary(args, reports, control, candidate)
        if args.out:
            _check_output(args.out)
            kit.save_history(report, args.out)
        print(summary)
        return kit.EXIT[report["verdict"]]
    except ImportError:
        message = (
            "请在独立环境中安装依赖。"
            if zh
            else "Install the optional dependencies in a fresh environment."
        )
        message += " python3 -m pip install -r integrations/oscar_orders/requirements.txt"
    except OSError:
        message = (
            "无法读取样本或写入报告。--out 须指向新目录或空目录，不能是符号链接。"
            if zh
            else "Cannot read the sample or write the report. Use a new or empty directory, not a symlink, for --out."
        )
    except ValueError:
        message = "样本、计划或判定未通过核对。" if zh else "Sample, plan or verdict verification failed."
    except Exception:  # noqa: BLE001 - Django and application exceptions may contain private records.
        message = (
            "本地 Oscar 运行异常，请在新进程中重试。"
            if zh
            else "Local Oscar run failed. Retry in a fresh process."
        )
    print(message, file=sys.stderr)
    return 2

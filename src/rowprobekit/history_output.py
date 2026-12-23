"""Share only validated structural receipts. No requests, business data or source names."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path

from .history_report import _findings, _uncertain, cell_status, validate_history
from .output import _html, _write, json_document
from .receipts import _checks
from .spec import Obj, require

_MESSAGES = {
    "match": ("reply matched", "回复相同"),
    "different": ("value mismatch", "返回值不符"),
    "extra": ("extra fields or items", "多返回了字段或列表项"),
    "missing_fields": ("missing fields or items", "少返回了字段或列表项"),
    "fields_changed": ("field set changed", "有字段或列表项增减"),
    "unexpected_denial": ("allowed read denied", "应允许的读取被拒绝"),
    "unexpected_reply": ("reply despite required refusal", "应拒绝却返回了内容"),
    "unavailable": ("reply unavailable", "未能取得回复"),
    "missing_call": ("missing call record", "缺少调用记录"),
}
_ORIGINS = {
    "different": ("wrong record origin", "记录来源不符"),
    "missing": ("missing origin evidence", "缺少来源证据"),
}


def history_assets() -> tuple[str, str]:
    folder = files("rowprobekit").joinpath("templates")
    css = folder.joinpath("history.css").read_text(encoding="utf-8")
    js = "\n".join(
        folder.joinpath(f).read_text(encoding="utf-8") for f in ("history-reader.js", "history.js")
    )
    return css, js


def _description(finding: Obj, zh: bool) -> str:
    message = _MESSAGES[finding["reply"]][zh]
    if finding["origin"] in _ORIGINS:
        message += ("，" if zh else ", ") + _ORIGINS[finding["origin"]][zh]
    if len(finding["prefix"]) > 1 and finding["cold"] == "pass":
        message += "。末步单独执行时通过" if zh else ". The last step passed in isolation"
    return message


def history_summary(report: Obj, *, zh: bool = False, limit: int = 4) -> str:
    validate_history(report)
    require(type(limit) is int and 1 <= limit <= 20, "Choose a limit between 1 and 20")
    summary = report["summary"]
    lines = [
        f"# {report['verdict'].upper()} · `{report['suite']}`",
        "",
        f"`{report['before']}` → `{report['after']}`",
        "",
        (
            "| 版本 | 实际 / 计划调用 | 单独通过 | 全部通过 | 失败 | 待复核 |"
            if zh
            else "| Build | Calls / planned | Cold pass | All pass | Fail | Review |"
        ),
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for side in ("before", "after"):
        counts = summary[side]
        total = counts["all"]
        lines.append(
            f"| `{report[side]}` | {counts['calls']} / {summary['scheduled']} | "
            f"{counts['cold']['pass']} / {len(report['steps'])} | {total['pass']} / {summary['paths']} | "
            f"{total['fail']} | {total['review']} |"
        )
    traced = sum(s["trace"] for s in report["steps"])
    reads = sum(s["kind"] == "read" for s in report["steps"])
    if report["outputs_only"] or not traced:
        note = (
            "仅核对回复与拒绝，未核对来源。" if zh else "Reply and refusal checks only. Origins unchecked."
        )
    else:
        note = (
            f"已为 {traced}/{reads} 个读取步骤指定来源约束。"
            if zh
            else f"{traced}/{reads} read steps have an origin requirement."
        )
    lines.extend(["", note])
    findings = _findings(report, "after")
    # Include reference gaps that still block an otherwise clean path.
    blockers = [f for f in _findings(report, "before", gate="review") if _uncertain(f)]
    if blockers:
        lines.extend(
            ["", "基准证据不全，需要复核。" if zh else "Missing reference evidence requires review."]
        )
    items = [("after", f) for f in findings] + [("before", f) for f in blockers]
    if not items:
        items = [("before", f) for f in _findings(report, "before")]
    if items:
        lines.extend(["", "## 需关注的调用顺序" if zh else "## Flagged sequences", ""])
        groups = {}
        for side, finding in items:
            groups.setdefault((side, finding["reply"], finding["origin"]), finding)
        for (side, _, _), f in list(groups.items())[:limit]:
            path = " → ".join(f["prefix"])
            attempt = f["attempt"]
            where = f"第 {attempt} 轮" if zh else f"pass {attempt}"
            lines.append(f"- `{report[side]}` · `{path}` · {where} · {_description(f, zh)}")
        if len(groups) > limit:
            lines.append(
                f"- 另有 {len(groups) - limit} 类，见完整报告。"
                if zh
                else f"- {len(groups) - limit} more groups in the full receipt."
            )
    lines += [
        "",
        "只覆盖给定顺序。每条路径独立初始化两次。来源指回复关联的记录，物理读取范围另行观测。"
        if zh
        else "Two fresh runs per path. Results cover these sequences only. Origins identify logical records. "
        "Physical reads need separate instrumentation.",
        "",
        f"Plan SHA-256 `{report['plan_sha256']}`",
        "",
    ]
    return "\n".join(lines)


def history_documents(report: Obj) -> dict[str, str]:
    summary = history_summary(report)
    entries = []
    for path in report["paths"]:
        issues = []
        for side in ("before", "after"):
            for attempt, row in enumerate(path[side], start=1):
                for n, c in enumerate(row, start=1):
                    if cell_status(c) != "pass" and c["reply"] != "skipped":
                        issues.append(f"{side} / {attempt} / {n} / {c['reply']} / {c['origin']}")
        entries.append((" → ".join(path["path"]), path["gate"], "\n".join(issues)))
    css, js = history_assets()
    return {
        "history.json": json_document(report),
        "junit.xml": _checks("history." + report["suite"], entries),
        "summary.md": summary,
        "index.html": _html({"history": report, "reports": []}, site_style=css, site_js=js),
    }


def save_history(report: Obj, out_dir: str | Path) -> Path:
    root = Path(out_dir)
    _write(root, history_documents(report))
    return root / "index.html"

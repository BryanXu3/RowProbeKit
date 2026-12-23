"""Short Markdown summaries of validated comparison and release documents."""

from __future__ import annotations

from .engine import UNCERTAIN
from .history_spec import REPORT as HISTORY
from .release import REVIEW, validate_review
from .spec import Obj, require
from .wire import validate_report

_REASONS = {
    "MISSING_CALL": ("A scheduled call is missing", "缺少计划内的调用"),
    "UNAVAILABLE": ("A reply was unavailable", "未能获取回复"),
    "UNSTABLE": ("Replies differed across attempts", "两轮回复不一致"),
    "SOURCE_MISSING": ("Row evidence is incomplete", "取行证据不完整"),
    "SOURCE_MISMATCH": ("Selected rows differ from the contract", "选中行与预期不符"),
    "VALUE_MISMATCH": ("The return value differs from the contract", "返回值与预期不符"),
    "EXTRA_FIELDS": ("Extra fields or list items", "多返回了字段或列表项"),
    "MISSING_FIELDS": ("Missing fields or list items", "缺少字段或列表项"),
    "INVARIANT_CHANGED": ("The output changed when it should stay fixed", "应保持不变的输出发生了变化"),
    "RESPONSIVE_STUCK": ("The expected output change was absent", "应变化的输出保持不变"),
    "UNEXPECTED_DENIAL": ("An allowed call was denied", "应成功的调用遭到拒绝"),
    "DENIAL_NOT_ENFORCED": ("A call requiring refusal succeeded", "应拒绝的调用成功了"),
    "NEW_TOOL": ("Tool outside the approval", "出现未获批的工具"),
    "TOOL_ABSENT": ("Approved tool missing from the inventory", "候选清单缺少已获批工具"),
    "GRANT_ADDED": ("New grants", "新增授权"),
    "GRANT_REMOVED": ("Removed grants", "移除授权"),
    "GRANT_UNTESTED": ("Approved grants without linked tests", "已获批授权缺少关联测试"),
    "DEFINITION_CHANGED": ("Tool definition changed", "工具定义有变动"),
}


def _selection(world: Obj, expected: int | None) -> tuple[str, str]:
    """Distinguish wrong keys from repeat reads of an expected key."""
    if expected is None:
        if not world.get("expect_no_rows"):
            return _REASONS["SOURCE_MISMATCH"]
        if world["status"] == "denied":
            return "Rows selected before refusal", "拒绝前已选中行"
        return "Rows selected under a zero-row rule", "应选中 0 行，实际选中了记录"
    if world["status"] == "unknown":
        return "Reply unresolved, row mismatch observed", "回复未定，取行证据已显示不符"
    if world.get("expect_no_rows"):
        if world["status"] == "denied":
            return "Rows fetched before refusal", "拒绝前已取行"
        return "Rows fetched under a zero-row rule", "应取 0 行，实际取行数大于 0"
    slots = world["fetches"]
    if any(s and s.get("other") and s["matched"] == expected for s in slots):
        if world["value"] == "match":
            return "Output matched, extra rows fetched", "返回值符合预期，多取了目标以外的行"
        return "Extra rows fetched alongside all targets", "取到了全部目标行和额外的行"
    if any(s and s.get("other") for s in slots):
        return "Non-target rows fetched", "取到了目标以外的行"
    return "Target keys missing from fetched rows", "取到的行未覆盖全部目标"


def _attempt(slot: Obj | None, expected: int, zh: bool) -> str:
    if slot is None:
        return "缺少调用" if zh else "missing call"
    parts = [slot["status"]]
    if "count" not in slot:
        parts.append("未观测取行" if zh else "rows unobserved")
    else:
        parts.append(f"{slot['count']} 行" if zh else f"rows {slot['count']}")
        if not slot["complete"]:
            parts.append("观测不完整" if zh else "partial")
        if expected:
            parts.append(("目标键 " if zh else "target keys ") + f"{slot['matched']}/{expected}")
            if slot["other"]:
                parts.append(("其他键 " if zh else "other keys ") + str(slot["other"]))
        if slot["unknown"]:
            parts.append(("行标识未知 " if zh else "unidentified rows ") + str(slot["unknown"]))
    return ("，" if zh else ", ").join(parts)


def _evidence(case: Obj, world: Obj, zh: bool) -> str:
    if "fetches" not in world:
        return ""
    expected = 0 if world["kind"] == "deny" else case["expected_rows"]
    attempts = [
        (f"第 {i} 轮 " if zh else f"Attempt {i} ") + _attempt(slot, expected, zh)
        for i, slot in enumerate(world["fetches"], 1)
    ]
    if not expected:
        attempts.insert(0, "要求 0 行" if zh else "Expected 0 rows")
    return " · ".join(attempts)


def _issues(report: Obj, tools: list[Obj], zh: bool):
    # Behavior and incomplete-evidence flags already have condition-level explanations.
    for tool in tools:
        for code in tool["codes"]:
            if code in ("BEHAVIOR_FAILED", "EVIDENCE_INCOMPLETE"):
                continue
            detail = f"`{tool['id']}`"
            if code == "NEW_TOOL":
                detail += " · 行为未测试" if zh else " · behavior untested"
            elif code == "DEFINITION_CHANGED":
                detail += " · " + ", ".join(f"`{part}`" for part in tool["changed"])
            elif code == "GRANT_UNTESTED":
                count = tool["coverage"]["unlinked"]
                detail += f" · 未关联 {count} 项" if zh else f" · {count} unlinked"
            elif code in ("GRANT_ADDED", "GRANT_REMOVED"):
                detail += f" · +{tool['grants']['added']} / −{tool['grants']['removed']}"
            fail = code in ("GRANT_ADDED", "NEW_TOOL")
            yield (not fail, code, _REASONS[code][zh]), (detail, "")

    # Only the baseline's evidence gaps can hold the candidate for review.
    for side in ("after", "before"):
        for case in report["cases"]:
            for world in case[side]["worlds"]:
                if not world["codes"]:
                    continue
                location = f"`{case['tool']}` / `{case['id']}` / `{world['id']}`"
                location += (" · 回复 " if zh else " · reply ") + world["status"]
                evidence = _evidence(case, world, zh)
                for code in world["codes"]:
                    if side == "before" and code not in UNCERTAIN:
                        continue
                    reason = _REASONS[code]
                    if code == "SOURCE_MISMATCH":
                        reason = _selection(world, case.get("expected_rows"))
                    label = reason[zh]
                    if side == "before":
                        label = ("基线 · " if zh else "Baseline · ") + label
                    yield (code in UNCERTAIN, code, label), (location, evidence)


def format_brief(document: Obj, *, language: str = "en", limit: int = 4) -> str:
    """Explain one example per issue group. Validation checks consistency, not origin."""
    require(type(language) is str and language in ("en", "zh"), "Choose en or zh for the brief")
    require(type(limit) is int and 1 <= limit <= 20, "Use an integer limit from 1 to 20")
    require(type(document) is dict and type(document.get("format")) is str, "Expected a report or review")
    zh = language == "zh"
    if document["format"] == HISTORY:
        from .history_output import history_summary

        return history_summary(document, zh=zh, limit=limit)
    if document["format"] == REVIEW:
        validate_review(document)
        report = document["behavior"]
        tools = document["tools"]
    else:
        validate_report(document)
        report, tools = document, []

    groups = {}
    for key, example in _issues(report, tools, zh):
        groups.setdefault(key, []).append(example)
    pending = sum(key[0] for key in groups)
    failed = len(groups) - pending
    heading = f"### RowProbeKit · {document['verdict'].upper()} · `{report['suite']}`"
    heading += f" · `{report['before']}` → `{report['after']}`"
    passed = f"{report['summary']['candidate']['pass']}/{report['summary']['cases']}"
    summary = f"候选用例通过 {passed}" if zh else f"Candidate passed {passed} cases"
    if tools:
        summary = ("行为 " if zh else "Behavior ") + report["verdict"].upper() + " · " + summary
    fixed = report["summary"]["transitions"]["fixed"]
    if fixed:
        summary += (" · 已修复 " if zh else " · Fixed ") + str(fixed)
    if groups:
        summary += (
            f" · {failed} 组确认不符 · {pending} 组待复核"
            if zh
            else f" · Issue groups {failed} FAIL / {pending} REVIEW"
        )
    lines = [heading, "", summary, ""]

    # Prefer per-attempt evidence, then a condition the reader has not seen yet.
    ordered = sorted(groups, key=lambda key: key[0])
    shown = set()
    for key in ordered[:limit]:
        uncertain, code, reason = key
        examples = groups[key]
        where, evidence = max(examples, key=lambda pair: (bool(pair[1]), pair not in shown))
        status = "REVIEW" if uncertain else "FAIL"
        times = f" ×{len(examples)}" if len(examples) > 1 else ""
        lines.append(f"- **{status}** {reason} · `{code}`{times} · {where}")
        if evidence and (where, evidence) not in shown:
            lines.append(f"  - {evidence}")
        shown.add((where, evidence))
    if len(ordered) > limit:
        lines += [
            "",
            f"共 {len(ordered)} 组问题，列出其中 {limit} 组。其余见完整报告。"
            if zh
            else f"Showing {limit} of {len(ordered)} issue groups. See the full report for the rest.",
        ]
    if not groups:
        lines.append("结论仅限于所给检查。" if zh else "The result covers only the supplied checks.")
    return "\n".join(lines) + "\n"

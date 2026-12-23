"""Offline release reviews and exact grant diffs. No captures or live tool descriptions."""

from __future__ import annotations

from importlib.resources import files
from pathlib import Path
from xml.etree import ElementTree as ET

from .output import _html, _write, json_document
from .release import validate_review
from .scope import DIMENSIONS, diff_grants, normalize_grants
from .spec import Obj, require


def csv_document(rows: list[Obj]) -> str:
    """Only normalized identifiers can enter the CSV. No formulas or free text."""
    return (
        ",".join(DIMENSIONS)
        + "\n"
        + "".join(",".join(row[k] for k in DIMENSIONS) + "\n" for row in normalize_grants(rows))
    )


def desk_assets() -> tuple[str, str]:
    folder = files("rowprobekit").joinpath("templates")
    css = folder.joinpath("desk.css").read_text(encoding="utf-8")
    js = "\n".join(folder.joinpath(f).read_text(encoding="utf-8") for f in ("access.js", "review.js"))
    return css, js


def _page(desk: Obj) -> str:
    css, js = desk_assets()
    return _html({"desk": desk, "reports": []}, site_style=css, site_js=js)


def review_summary(receipt: Obj) -> str:
    validate_review(receipt)
    report = receipt["behavior"]
    lines = [
        f"# {receipt['verdict'].upper()} · `{report['suite']}`",
        "",
        f"Builds `{report['before']}` → `{report['after']}`",
        "",
        "| Tool | Decision | Behavior | Grants + / − | Findings |",
        "| --- | --- | --- | --- | --- |",
    ]
    for t in receipt["tools"]:
        g = t["grants"]
        codes = ", ".join(f"`{code}`" for code in t["codes"]) or "—"
        lines.append(
            f"| `{t['id']}` | {t['verdict']} | {t['behavior']} | +{g['added']} / −{g['removed']} | {codes} |"
        )
    lines += ["", "## Evidence", ""]
    for tool in receipt["tools"]:
        if "coverage" in tool:
            counts = tool["coverage"]
            lines.append(
                f"- `{tool['id']}` · {counts['linked']} linked grants, {counts['unlinked']} unlinked, "
                f"{counts['passing']} retained with a passing case"
            )
    for key, row in report["summary"]["evidence"]["after"].items():
        lines.append(
            f"- {key} · {row['match']} match, {row['mismatch']} contradict, {row['unknown']} unknown"
        )
    for case in report["cases"]:
        for problem in case["after"]["findings"]:
            lines.append(f"- `{case['id']}` / `{problem['probe']}` · `{problem['code']}`")
    lines += [
        "",
        f"Approval SHA-256 `{receipt['approval_sha256']}`",
        "",
        "Verify against the protected approval and original inputs. "
        "The review covers the supplied inventory and tested conditions only.",
        "",
    ]
    return "\n".join(lines)


def _checks(suite: str, entries: list[tuple[str, str, str]]) -> str:
    root = ET.Element(
        "testsuite",
        name="rowprobekit." + suite,
        tests=str(len(entries)),
        failures=str(sum(v == "fail" for _, v, _ in entries)),
        errors=str(sum(v == "review" for _, v, _ in entries)),
        skipped="0",
    )
    for label, status, reason in entries:
        case = ET.SubElement(root, "testcase", classname="rowprobekit." + suite, name=label)
        if status != "pass":
            failure = status == "fail"
            ET.SubElement(
                case,
                "failure" if failure else "error",
                type="policy" if failure else "inconclusive",
                message=status,
            ).text = reason
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def review_documents(receipt: Obj) -> dict[str, str]:
    # The per-tool gate includes the behavior result. Never publish the raw
    # behavior verdict as the overall CI result when the grant list changed.
    summary = review_summary(receipt)
    entries = []
    for tool in receipt["tools"]:
        issues = [
            f"{case['id']} / {finding['probe']} / {finding['code']}"
            for case in receipt["behavior"]["cases"]
            if case["tool"] == tool["id"]
            for finding in case["after"]["findings"]
        ]
        entries.append((tool["id"], tool["verdict"], "\n".join([*tool["codes"], *issues])))
    return {
        "review.json": json_document(receipt),
        "summary.md": summary,
        "junit.xml": _checks("review", entries),
        "index.html": _page({"review": receipt}),
    }


def save_review(receipt: Obj, out_dir: str | Path) -> Path:
    """Write a structurally checked receipt. The caller must verify its origin."""
    root = Path(out_dir)
    _write(root, review_documents(receipt))
    return root / "index.html"


def save_access(approved: list[Obj], candidate: list[Obj], out_dir: str | Path) -> Path:
    """Keep the canonical inputs in the offline view so each change can be explained."""
    before = normalize_grants(approved)
    after = normalize_grants(candidate)
    result = diff_grants(before, after)
    reason = (
        "GRANT_ADDED" if result["added"] else "GRANT_REMOVED" if result["removed"] else "EMPTY_INVENTORY"
    )
    contents = {
        "access.json": json_document(result),
        "added.csv": csv_document(result["added"]),
        "removed.csv": csv_document(result["removed"]),
        "junit.xml": _checks("access", [("exact-grants", result["verdict"], reason)]),
        "index.html": _page({"access": {"approved": before, "candidate": after}}),
    }
    root = Path(out_dir)
    require(not root.is_symlink(), "Use a plain output directory")
    _write(root, contents)
    return root / "index.html"

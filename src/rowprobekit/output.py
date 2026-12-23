"""Portable reports. Only the engine's comparison output enters this layer."""

from __future__ import annotations

import json
import os
import tempfile
from importlib.resources import files
from pathlib import Path
from xml.etree import ElementTree as ET

from .spec import LIMIT, InputError, Obj, canonical, load, require
from .wire import validate_report


def json_document(value: Obj) -> str:
    pretty = json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    if len(pretty.encode("utf-8")) <= LIMIT:
        return pretty
    return canonical(value).decode("utf-8")


def _junit(report: Obj) -> str:
    cases = report["cases"]
    root = ET.Element(
        "testsuite",
        name="rowprobekit." + report["suite"],
        tests=str(len(cases)),
        failures=str(sum(c["gate"] == "fail" for c in cases)),
        errors=str(sum(c["gate"] == "review" for c in cases)),
        skipped="0",
    )
    for item in cases:
        test = ET.SubElement(root, "testcase", classname=item["tool"], name=item["id"])
        if item["gate"] == "pass":
            continue
        failed = item["gate"] == "fail"
        problem = ET.SubElement(
            test,
            "failure" if failed else "error",
            message=item["transition"],
            type="contract" if failed else "inconclusive",
        )
        problem.text = "\n".join(
            f"{side} / {issue['probe']} / {issue['code']}"
            for side in ("before", "after")
            for issue in item[side]["findings"]
        )
    ET.indent(root)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def _json_in_html(value: Obj) -> str:
    # Prevent markup breakouts even in documents opened directly from disk.
    text = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    return text.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")


def _html(bundle: Obj, *, site_style: str = "", site_js: str = "") -> str:
    root = files("rowprobekit").joinpath("templates")
    shell = root.joinpath("index.html").read_text(encoding="utf-8")
    for placeholder, resource in [
        ("%%STYLE%%", "style.css"),
        ("%%COPY%%", "copy.js"),
        ("%%READER%%", "reader.js"),
        ("%%SCRIPT%%", "app.js"),
    ]:
        shell = shell.replace(placeholder, root.joinpath(resource).read_text(encoding="utf-8"))
    shell = shell.replace("%%SITE_STYLE%%", site_style).replace("%%SITE_JS%%", site_js)
    require(shell.count("%%BUNDLE%%") == 1, "Invalid report template")
    return shell.replace("%%BUNDLE%%", _json_in_html(bundle))


def _previous(directory: Path, filenames: set[str], refresh: bool) -> dict[str, bytes]:
    """Never replace a hand-edited report, demo, or unrelated site."""
    found = set()
    for name in filenames:
        path = directory / name
        if path.is_symlink() or (path.exists() and not path.is_file()):
            raise InputError("Refusing a report destination that is not a regular file")
        if path.exists():
            found.add(name)
    if not found:
        return {}
    message = "Existing files do not match an unmodified report. Use a new output directory"
    require(refresh and found == filenames, message)
    try:
        prior = documents(load(directory / "report.json"))
    except InputError:
        raise InputError(message) from None
    snapshots = {}
    for name in filenames:
        path = directory / name
        raw = prior[name].encode("utf-8")
        require(path.stat().st_size == len(raw) and path.read_bytes() == raw, message)
        snapshots[name] = raw
    return snapshots


def _write(directory: Path, content: dict[str, str], *, refresh: bool = False) -> None:
    """Stage beside the destinations. Callers must use a separate directory per writer."""
    require(not directory.is_symlink(), "Refusing a symbolic link as a report directory")
    directory.mkdir(parents=True, exist_ok=True)
    previous = _previous(directory, set(content), refresh)
    with tempfile.TemporaryDirectory(dir=directory, prefix=".rowprobe-") as tmp:
        stage = Path(tmp)
        for name, data in content.items():
            with (stage / name).open("xb") as f:
                os.chmod(f.name, 0o600)
                f.write(data.encode("utf-8"))
            if name in previous:
                backup = stage / (name + ".bak")
                backup.write_bytes(previous[name])
                os.chmod(backup, 0o600)
        published = []
        try:
            for name in content:
                os.replace(stage / name, directory / name)
                published.append(name)
        except OSError:
            # Gracefully recover from common partial-write failures. This
            # cannot make a multi-file update crash-atomic on a filesystem.
            for name in reversed(published):
                if name in previous:
                    os.replace(stage / (name + ".bak"), directory / name)
                else:
                    (directory / name).unlink(missing_ok=True)
            raise


def documents(report: Obj) -> dict[str, str]:
    validate_report(report)
    return {
        "report.json": json_document(report),
        "junit.xml": _junit(report),
        "index.html": _html({"reports": [report]}),
    }


def save_report(report: Obj, out_dir: str | Path) -> Path:
    """Pass the unmodified output of compare(). Never pass an event log or user object."""
    root = Path(out_dir)
    _write(root, documents(report), refresh=True)
    return root / "index.html"

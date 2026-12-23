"""File-based release workflows. No function imports or commands from user input."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from .aliasing import alias_pair
from .engine import EXIT
from .key_audit import key_document, key_summary
from .output import _write
from .receipts import json_document, save_access, save_review
from .recordings import review_recordings
from .release import fingerprint, pin, review
from .scope import MAX_BYTES, diff_grants, parse_grants
from .spec import InputError, Obj, canonical, load, require


def add_commands(subs) -> None:
    audit = subs.add_parser(
        "keys",
        help="Find untested missing equality filters in one local fixture.",
        allow_abbrev=False,
    )
    audit.add_argument("plan", type=Path)
    audit.add_argument("--omit", nargs="+", metavar="FIELD", help="Inspect these dropped filters together.")
    audit.add_argument("--json", action="store_true", help="Print the machine-readable result.")
    approval = subs.add_parser(
        "pin",
        help="Record a reviewed baseline. Protect the resulting file independently.",
        allow_abbrev=False,
    )
    approval.add_argument("contract", type=Path)
    approval.add_argument("baseline", type=Path)
    approval.add_argument("surface", type=Path)
    approval.add_argument("--out", type=Path, required=True, help="New approval JSON file. No overwrite.")
    approval.add_argument(
        "--coverage", type=Path, help="Optional reviewed case-to-grant links and coverage policy."
    )
    release = subs.add_parser(
        "review",
        help="Check a candidate against a pinned baseline and grant inventory.",
        allow_abbrev=False,
    )
    release.add_argument("contract", type=Path)
    release.add_argument("baseline", type=Path)
    release.add_argument("candidate", type=Path)
    release.add_argument("--lock", type=Path, required=True, help="Protected pin from the accepted build.")
    logs = subs.add_parser(
        "replay",
        help="Check two pre-recorded runs of one tool against a test plan.",
        allow_abbrev=False,
    )
    logs.add_argument("plan", type=Path)
    logs.add_argument("approved", type=Path)
    logs.add_argument("candidate", type=Path)
    release.add_argument(
        "--surface", type=Path, required=True, help="Candidate tool definitions and grants."
    )
    for parser in (release, logs):
        parser.add_argument(
            "--verify", type=Path, help="Require a previous review.json to equal this rerun."
        )
        parser.add_argument(
            "--expect-lock", metavar="SHA256", help="Trusted canonical approval fingerprint."
        )
    access = subs.add_parser(
        "access", help="Compare two CSV files of exact grant aliases.", allow_abbrev=False
    )
    access.add_argument("approved", type=Path)
    access.add_argument("candidate", type=Path)
    access.add_argument(
        "--aliases",
        action="store_true",
        help="Replace local labels with pair-specific codes in memory. Never reuse these codes across comparisons.",
    )
    for parser in (release, access, logs):
        parser.add_argument("--out", type=Path, help="Write local evidence to a fresh directory.")
        parser.add_argument("--json", action="store_true", help="Print the machine-readable result.")


def _input(label: str, path: Path, *, csv: bool = False, raw: bool = False):
    try:
        require(path.is_file(), "Expected a regular local file")
        if csv:
            with path.open("rb") as stream:
                data = stream.read(MAX_BYTES + 1)
                return data if raw else parse_grants(data)
        return load(path)
    except InputError as exc:
        raise InputError(f"{label} input: {exc}") from None
    except (RuntimeError, OSError):
        raise InputError(f"Cannot open {label} input") from None


def _status(report: Obj) -> str:
    behavior = report["behavior"]
    lines = [
        f"{report['verdict'].upper()}  {behavior['suite']}  {behavior['before']} -> {behavior['after']}",
        f"approval  {report['approval_sha256']}",
    ]
    for item in report["tools"]:
        grants = item["grants"]
        lines.append(
            f"  {item['id']}  {item['verdict']}  behavior {item['behavior']}  "
            f"grants +{grants['added']} -{grants['removed']}  {', '.join(item['codes'])}".rstrip()
        )
    for case in behavior["cases"]:
        if issues := case["after"]["findings"]:
            first = issues[0]
            lines.append(f"  {case['id']} / {first['probe']}  {first['code']}  ({len(issues)} findings)")
    return "\n".join(lines)


def _new_directory(path: Path | None) -> None:
    if path is not None:
        require(
            not path.is_symlink() and (not path.exists() or path.is_dir() and not any(path.iterdir())),
            "Use a new or empty output directory",
        )


def execute(args: argparse.Namespace) -> int:
    if args.command == "keys":
        report = key_document(_input("key fixture", args.plan), omit=args.omit)
        print(json.dumps(report, ensure_ascii=False) if args.json else key_summary(report))
        return EXIT[report["verdict"]]
    if args.command == "access":
        _new_directory(args.out)
        approved = _input("approved", args.approved, csv=True, raw=args.aliases)
        current = _input("candidate", args.candidate, csv=True, raw=args.aliases)
        if args.aliases:
            pair = alias_pair(approved, current)
            approved, current = pair["approved"], pair["candidate"]
            del pair
            if not args.json:
                print("Local aliases apply only to this pair. They do not guarantee anonymity.")
        diff = diff_grants(approved, current)
        if args.out:
            save_access(approved, current, args.out)
        print(
            json.dumps(diff, sort_keys=True)
            if args.json
            else f"{diff['verdict'].upper()}  {diff['approved']} -> {diff['candidate']}  "
            f"{diff['retained']} retained  +{len(diff['added'])} -{len(diff['removed'])}  "
            f"{len(diff['recombined'])} recombined"
        )
        return EXIT[diff["verdict"]]
    if args.command == "replay":
        _new_directory(args.out)
        report = review_recordings(
            _input("plan", args.plan),
            _input("approved", args.approved),
            _input("candidate", args.candidate),
            expected_lock=args.expect_lock,
        )
        return _publish(args, report)
    spec = _input("contract", args.contract)
    before = _input("baseline", args.baseline)
    surface = _input("surface", args.surface)
    if args.command == "pin":
        coverage = _input("coverage", args.coverage) if args.coverage else None
        result = pin(spec, before, surface, coverage=coverage)
        require(args.out.name not in ("", ".", ".."), "Provide a new approval file")
        _write(args.out.parent, {args.out.name: json_document(result)})
        print(f"Approval SHA-256  {fingerprint(result)}")
        return 0
    _new_directory(args.out)
    lock = _input("approval", args.lock)
    candidate = _input("candidate", args.candidate)
    report = review(spec, before, candidate, lock, surface, expected_lock=args.expect_lock)
    return _publish(args, report)


def _publish(args: argparse.Namespace, report: Obj) -> int:
    if args.verify:
        previous = _input("review", args.verify)
        require(canonical(previous) == canonical(report), "Stored review differs from fresh evidence")
        if not args.json:
            print("Review matches a fresh evaluation.")
    if args.out:
        save_review(report, args.out)
    print(json.dumps(report, sort_keys=True, separators=(",", ":")) if args.json else _status(report))
    return EXIT[report["verdict"]]

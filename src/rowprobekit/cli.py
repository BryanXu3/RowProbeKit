"""Command line interface. The check subcommand consumes local JSON, never code."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import sys
from contextlib import contextmanager, nullcontext
from importlib.resources import files
from pathlib import Path

from . import __version__
from .brief import format_brief
from .coverage_cli import add_coverage, execute_coverage
from .engine import EXIT, compare
from .history import HistoryTrial
from .history_cli import HistoryExample, add_history, execute_history
from .history_demo import expense_plan
from .lookup_sequence import LookupSequence
from .output import save_report
from .pairing import add_pairs, execute_pairs
from .query import METHODS, SAMPLES, QueryExample, pickup_fixture
from .release_cli import add_commands, execute
from .schedule_cli import add_schedule, execute_schedule
from .showcase import demo
from .snapshots_cli import add_snapshots, execute_snapshots
from .spec import InputError, Obj, load, require


def _summary(report: Obj) -> str:
    counts = report["summary"]
    lines = [
        f"{report['verdict'].upper()}  {report['suite']}  {report['before']} -> {report['after']}",
        "  ".join(f"{n} {name}" for name, n in counts["transitions"].items() if n),
    ]
    for category, counts_by_value in counts["evidence"]["after"].items():
        total = sum(counts_by_value.values())
        if total:
            lines.append(
                f"  {category}: {counts_by_value['match']}/{total} match, "
                f"{counts_by_value['mismatch']} contradict, {counts_by_value['unknown']} unknown"
            )
    for case in report["cases"]:
        if case["transition"] == "stable":
            continue
        reasons = []
        for side in ("after", "before"):
            if side == "before" and case["before"]["verdict"] == "pass":
                continue
            problems = case[side]["findings"]
            if problems:
                by_code = dict.fromkeys(f["code"] for f in problems)
                reasons.append(f"{side} " + ", ".join(by_code))
        lines.append(f"  {case['id']}  {case['transition']}  {' | '.join(reasons)}")
    return "\n".join(lines)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="rowprobekit",
        description="Paired record checks for read-only tools.",
        epilog="check, snapshots, query, history, review and explain exit 0 pass, 1 failure, 2 invalid input, 3 evidence needs review.",
        allow_abbrev=False,
    )
    parser.add_argument("--version", action="version", version=f"RowProbeKit {__version__}")
    subs = parser.add_subparsers(dest="command", required=True)
    init = subs.add_parser(
        "init", help="Create a small, editable, offline unittest for a pair of records.", allow_abbrev=False
    )
    init.add_argument(
        "--out",
        type=Path,
        default=Path("rowprobe-starter"),
        help="New or empty directory (default rowprobe-starter).",
    )
    start_mode = init.add_mutually_exclusive_group()
    start_mode.add_argument(
        "--sqlite",
        action="store_true",
        help="Generate a private editable SQLite test with a deliberate over-read.",
    )
    start_mode.add_argument(
        "--release",
        action="store_true",
        help="Start with a two-tool release and editable synthetic inputs.",
    )
    start_mode.add_argument(
        "--history",
        action="store_true",
        help="Start an editable sequence test with a deliberate shared-cache error.",
    )
    add_snapshots(subs)
    add_history(subs)
    add_coverage(subs)
    add_pairs(subs)
    add_schedule(subs)
    query = subs.add_parser(
        "query",
        help="Exercise a synthetic keys-v1 fixture against a built-in SQLite query.",
        allow_abbrev=False,
    )
    source = query.add_mutually_exclusive_group()
    source.add_argument("fixture", nargs="?", type=Path, help="Optional local keys-v1 file")
    source.add_argument("--sample", choices=SAMPLES, help="Public fixture (default same_before)")
    query.add_argument("--method", choices=METHODS, default="filter", help="Candidate (default filter)")
    focus = query.add_mutually_exclusive_group()
    focus.add_argument("--keep-all", action="store_true", help="Use every filter, overriding fixture.omit")
    focus.add_argument("--omit", nargs="+", help="Filter names to drop, overriding fixture.omit")
    query.add_argument(
        "--presence", action="store_true", help="Also remove unrelated rows and isolate the target"
    )
    query.add_argument(
        "--no-match",
        action="store_true",
        help="Try absent one-field key changes. Require a refusal with zero fetched rows.",
    )
    query.add_argument(
        "--rotate", action="store_true", help="Try every cyclic shift of the insertion order"
    )
    query.add_argument(
        "--edits",
        type=Path,
        help="Private JSON mapping each row alias to a legal change of the output column",
    )
    query.add_argument("--out", type=Path, help="Write redacted HTML, JSON and JUnit")
    query.add_argument("--json", action="store_true", help="Print only the redacted report")
    query.add_argument(
        "--test",
        type=Path,
        help="Create a new private .py test with synthetic input values outside the report",
    )
    example = subs.add_parser(
        "demo", help="Generate synthetic SQLite captures and an interactive comparison.", allow_abbrev=False
    )
    example.add_argument(
        "--out",
        type=Path,
        default=Path("rowprobe-demo"),
        help="New or empty directory (default rowprobe-demo).",
    )
    check = subs.add_parser(
        "check", help="Evaluate two local captures against the same frozen contract.", allow_abbrev=False
    )
    check.add_argument("contract", type=Path)
    check.add_argument("before", type=Path)
    check.add_argument("after", type=Path)
    check.add_argument(
        "--out",
        type=Path,
        help="Write index.html, report.json, junit.xml. Only refresh intact reports from this version.",
    )
    check.add_argument("--json", action="store_true", help="Print the comparison as JSON instead of text.")
    explain = subs.add_parser(
        "explain",
        help="Print a short Markdown brief for a saved report or release review and retain its exit status.",
        allow_abbrev=False,
    )
    explain.add_argument("document", type=Path, help="A local report.json, history.json or review.json")
    explain.add_argument("--lang", choices=("en", "zh"), default="en", help="Brief language (default en)")
    explain.add_argument(
        "--limit", type=int, default=4, metavar="N", help="Issue groups to show (1–20, default 4)"
    )
    add_commands(subs)
    return parser


def _private_test(destination: Path, example: QueryExample | HistoryExample | LookupSequence):
    require(
        destination.suffix == ".py" and not destination.is_symlink() and not destination.exists(),
        "Use a new .py test path",
    )
    return _private_file(destination, example.test_script().encode("utf-8"))


@contextmanager
def _private_file(destination: Path, payload: bytes):
    fd = os.open(destination, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    identity = os.fstat(fd)
    saved = done = False
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(payload)
        saved = True
        yield
        done = True
    finally:
        if not done:
            # A test or plan may contain private inputs. Roll back our own file only.
            try:
                if os.path.samestat(destination.lstat(), identity) and (
                    not saved
                    or destination.stat().st_size == len(payload)
                    and destination.read_bytes() == payload
                ):
                    destination.unlink()
            except FileNotFoundError:
                pass


def _query(args) -> int:
    data = load(args.fixture) if args.fixture else pickup_fixture(args.sample or "same_before")
    example = QueryExample(
        data,
        method=args.method,
        omit=[] if args.keep_all else args.omit,
        presence=args.presence,
        no_match=args.no_match,
        rotate=args.rotate,
        edits=load(args.edits) if args.edits else None,
    )
    report = example.compare()
    if args.test and args.out:
        require(
            not args.test.resolve().is_relative_to(args.out.resolve()),
            "Keep the private test outside the report directory",
        )
    if args.out and args.edits:
        require(
            not args.edits.resolve().is_relative_to(args.out.resolve()),
            "Keep the private edits file outside the report directory",
        )
    if args.out and args.fixture:
        require(
            not args.fixture.resolve().is_relative_to(args.out.resolve()),
            "Keep the private fixture outside the report directory",
        )
    with _private_test(args.test, example) if args.test else nullcontext():
        if args.out:
            save_report(report, args.out)
    if args.no_match and not args.json:
        positions = ", ".join(f"absent-{data['match'].index(f) + 1:02d}" for f in example.absent_columns)
        print(f"No-match checks: {len(example.absent_columns)}/{len(data['match'])} fields ({positions})")
    print(json.dumps(report, sort_keys=True) if args.json else _summary(report))
    return EXIT[report["verdict"]]


def main(argv=None) -> int:
    args = _parser().parse_args(argv)
    try:
        if args.command == "snapshots":
            return execute_snapshots(args)
        if args.command == "explain":
            document = load(args.document)
            print(format_brief(document, language=args.lang, limit=args.limit), end="")
            return EXIT[document["verdict"]]
        if args.command == "coverage":
            return execute_coverage(args, _private_file)
        if args.command == "schedule":
            return execute_schedule(args, _private_file)
        if args.command == "pairs":
            return execute_pairs(args, _private_file)
        if args.command == "history":
            return execute_history(args, _private_test, _private_file)
        if args.command == "query":
            return _query(args)
        if args.command in ("pin", "review", "access", "keys", "replay"):
            return execute(args)
        if args.command in ("demo", "init"):
            require(
                not args.out.is_symlink()
                and (not args.out.exists() or args.out.is_dir() and not any(args.out.iterdir())),
                "Use a new or empty directory",
            )
            if args.command == "init":
                if args.history:
                    args.out.mkdir(parents=True, exist_ok=True)
                    script = args.out / "test_rowprobe_history.py"
                    with _private_test(script, HistoryExample(HistoryTrial(expense_plan()), "shared")):
                        pass
                    here = Path("src/rowprobekit/cli.py")
                    prefix = "PYTHONPATH=src " if here.resolve() == Path(__file__).resolve() else ""
                    print("The first run fails on purpose. Set METHOD to safe to check the repair.")
                    print(prefix + shlex.join(["python3", "-B", str(script), "--check-only"]))
                    return 0
                if args.sqlite:
                    args.out.mkdir(parents=True, exist_ok=True)
                    script = args.out / "test_rowprobe_sqlite.py"
                    with _private_test(script, QueryExample(pickup_fixture())):
                        pass
                    here = Path("src/rowprobekit/cli.py")
                    prefix = "PYTHONPATH=src " if here.resolve() == Path(__file__).resolve() else ""
                    print(
                        "Created an example that fails on purpose. Change METHOD to exact to verify the fix."
                    )
                    print(prefix + shlex.join(["python3", "-B", str(script)]))
                    print("To run this exact file without writing a report:")
                    print(prefix + shlex.join(["python3", "-B", str(script), "--check-only"]))
                    return 0
                start = "starter_release.py.txt" if args.release else "starter.py.txt"
                file_name = "generate.py" if args.release else "test_lookup.py"
                template = files("rowprobekit").joinpath("templates", start)
                args.out.mkdir(parents=True, exist_ok=True)
                with (args.out / file_name).open("x", encoding="utf-8", newline="\n") as f:
                    f.write(template.read_text(encoding="utf-8"))
                here = Path("src/rowprobekit/cli.py")
                prefix = (
                    "PYTHONPATH=src "
                    if here.is_file() and here.resolve() == Path(__file__).resolve()
                    else ""
                )
                if args.release:
                    print(
                        "Created generate.py. Use synthetic data only and inspect the baseline before pinning."
                    )
                    print(prefix + shlex.join(["python3", "-B", str(args.out / file_name)]))
                    return 0
                print("Created test_lookup.py. Run from this directory with the same Python environment.")
                print(
                    prefix
                    + shlex.join(["python3", "-B", "-m", "unittest", "discover", "-s", str(args.out)])
                )
                return 0
            demo(args.out)
            print("Demo generated. Open index.html in the output directory.")
            print("Synthetic v2 contains deliberate failures. Compare v2-fixed for the clean control.")
            return 0
        paths = (args.contract, args.before, args.after)
        if args.out:
            targets = [
                (args.out / filename).resolve() for filename in ("report.json", "junit.xml", "index.html")
            ]
            require(
                all(path.resolve() not in targets for path in paths), "Refusing to overwrite an input file"
            )
        inputs = []
        for role, path in zip(("contract", "before", "after"), paths, strict=True):
            try:
                inputs.append(load(path))
            except InputError as error:
                raise InputError(f"{role}: {error}") from None
        report = compare(*inputs)
        if args.out:
            save_report(report, args.out)
        print(json.dumps(report, sort_keys=True) if args.json else _summary(report))
        return EXIT[report["verdict"]]
    except InputError as exc:
        print(f"rowprobekit: {exc}", file=sys.stderr)
    except (OSError, RuntimeError):
        print("rowprobekit: unable to read inputs or write reports", file=sys.stderr)
    return 2

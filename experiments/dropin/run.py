"""Repeat the two local integrations without mixing their Python interpreters."""

from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import sqlite3
import sys
from collections import Counter
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from rowprobekit import canonical, save_report

HERE = Path(__file__).resolve().parent


def verify_sources():
    digests = json.loads((HERE / "frozen.json").read_bytes())
    expected = {"BRIEF.md", "PLAN.md", "policy.py", "service.py", "before.py", "after.py", "truth.json"}
    if set(digests) != expected or any(
        hashlib.sha256((HERE / key).read_bytes()).hexdigest() != digest for key, digest in digests.items()
    ):
        raise ValueError("Frozen inputs differ from the original exercise")


def line_count(name):
    source = (HERE / name).read_text(encoding="utf-8")
    tree = ast.parse(source)
    ignored = set()
    if ast.get_docstring(tree):
        header = tree.body[0]
        ignored.update(range(header.lineno, header.end_lineno + 1))
    return sum(
        1
        for n, line in enumerate(source.splitlines(), 1)
        if n not in ignored and line.strip() and not line.lstrip().startswith("#")
    )


@contextmanager
def module(name):
    """Import one reviewed local file with its original short module name."""
    previous = sys.modules.get(name)
    spec = importlib.util.spec_from_file_location(name, HERE / (name + ".py"))
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    try:
        spec.loader.exec_module(obj)
        yield obj
    finally:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous


def _measure(name, label, truth):
    with module("policy") as policy, module("service") as service:
        calls = {"reference": [], "candidate": []}
        connections = []
        requests = []
        expected = []
        for req in [policy.REQUEST] * (1 + len(policy.EDITS)) + list(policy.DENIALS.values()):
            expected.extend([canonical(req)] * 2)

        def counted(fn, key):
            def invoke(db, request):
                if not isinstance(db, sqlite3.Connection):
                    raise ValueError("Unexpected connection type")
                connections.append(db)  # Retain identities so object IDs cannot be reused.
                requests.append(request)
                calls[key].append(canonical(request))
                return fn(db, request)

            return invoke

        candidates = service.handlers()
        if set(candidates) != set(truth):
            raise ValueError("Mismatched business inventory")
        policy.original = counted(policy.original, "reference")
        observed = {"verdict": "error", "report_valid": False, "redacted": False}
        try:
            with module(name) as adapter:
                report = adapter.evaluate(counted(candidates[label], "candidate"))
            with TemporaryDirectory() as tmp:
                save_report(report, tmp)
                descriptor = json.loads((Path(tmp) / "report.json").read_bytes())
                if descriptor != report:
                    raise ValueError("Export differs from the report")
            cases = report["cases"]
            report_ok = (
                len(cases) == 1
                and cases[0]["id"] == "reservation"
                and len(cases[0]["after"]["worlds"]) == 7
                and report["summary"]["expected_calls_per_build"] == len(expected)
            )
            raw = canonical(report).decode()
            # Exact synthetic sentinels, not a privacy proof. No SQL or arbitrary
            # user-supplied payload can be embedded in a validated report.
            private = {v for record in policy.ROWS.values() for v in record.values()} | set(
                policy.CHANGED.values()
            )
            observed.update(
                verdict=report["verdict"],
                report_valid=report_ok,
                redacted=not any(json.dumps(v) in raw for v in private),
                flags=sorted({f["code"] for f in cases[0]["after"]["findings"]}),
            )
        except Exception as error:  # noqa: BLE001 - preserve unsuccessful first attempts without their text
            observed["error_type"] = type(error).__name__
        observed["correct"] = observed["verdict"] == truth[label]["verdict"]
        observed["calls"] = {k: len(v) for k, v in calls.items()}
        observed["budget"] = all(Counter(values) == Counter(expected) for values in calls.values())
        observed["reset"] = len(connections) == len(set(map(id, connections))) == 2 * len(expected) and len(
            requests
        ) == len(set(map(id, requests)))
        return observed


def run(name):
    verify_sources()
    truth = json.loads((HERE / "truth.json").read_bytes())
    details = {k: _measure(name, k, truth) for k in sorted(truth)}
    eligible = [item for label, item in details.items() if not truth[label]["outside"]]
    summary = {
        "eligible": len(eligible),
        "outside": len(details) - len(eligible),
        "lines": line_count(name + ".py"),
    }
    for key in ("correct", "budget", "report_valid", "redacted", "reset"):
        summary[key] = sum(row[key] for row in eligible)
    return {"summary": summary, "details": details}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--one", choices=["before", "after"])
    args = parser.parse_args()
    results = {name: run(name) for name in ([args.one] if args.one else ["before", "after"])}
    if args.check:
        stored = json.loads((HERE / "results.json").read_bytes())
        if not all(stored[k] == value for k, value in results.items()):
            raise SystemExit("Replay differs from the first stored results")
        for name, result in results.items():
            print(name, result["summary"])
    else:
        print(json.dumps(results, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()

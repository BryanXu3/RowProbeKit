"""Check a trusted local RowProbeKit wheel offline, using Python 3.11+ with venv and ensurepip."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
REPORT = ("index.html", "report.json", "junit.xml")
DEMO = (*REPORT, "fixed.json", "fixed.xml")
CAPTURES = ("contract.json", "v1.json", "v2.json", "v2-fixed.json")
REVIEWS = {"proposed": 1, "expanded": 1, "renamed": 3, "gap": 3, "fixed": 0}
ACCESS = {"approved": 0, "candidate": 1, "empty": 3}
REVIEW_FILES = ("review.json", "index.html", "junit.xml", "summary.md")
ACCESS_FILES = ("access.json", "index.html", "junit.xml", "added.csv", "removed.csv")

PROBE = """
import sys
from importlib.metadata import version
from pathlib import Path
import rowprobekit

root = Path(sys.argv[1]).resolve()
package = Path(rowprobekit.__file__).resolve()
if Path(sys.prefix).resolve() != root or not package.is_relative_to(root):
    raise SystemExit(f"Unexpected import outside the temporary venv: {package}")
from rowprobekit import django_visibility
if not Path(django_visibility.__file__).resolve().is_relative_to(root) or "django" in sys.modules:
    raise SystemExit("Visibility module must load from the wheel without Django")
if not callable(django_visibility.check_visibility):
    raise SystemExit("Missing visibility checker")
if rowprobekit.check_latest(visible=["a"], source="b", expected=7, reply=7) != {
    "verdict": "fail", "source": "outside", "reply": "match"
}:
    raise SystemExit("Missing latest-record scope check")
if rowprobekit.check_latest_version(
    visible=["a"], source="a", expected=7, reply=7, expected_version=3, source_version=1
) != {"verdict": "fail", "source": "current", "version": "different", "reply": "match"}:
    raise SystemExit("Missing row revision check")
if rowprobekit.__version__ != version("rowprobekit"):
    raise SystemExit("Package and distribution versions disagree")
print("RowProbeKit", rowprobekit.__version__)
"""

# The checkout is not installed. Give only its generator the same import path as run.py.
SOURCE_GENERATOR = """
import runpy
import sys
sys.path.insert(0, sys.argv.pop(1))
runpy.run_path(sys.argv.pop(1), run_name="__main__")
"""


def same_files(reference, output, names):
    for name in names:
        if (reference / name).read_bytes() != (output / name).read_bytes():
            raise SystemExit(f"Wheel output {output.name}/{name} differs from {reference / name}")


HISTORY = ("history.json", "junit.xml", "summary.md", "index.html")
TRIGGERS = {
    # reason: (candidate, options, original gate exit, tested sequences, unresolved sequences)
    "complete": ("repeat", (), 1, 7, 0),
    "budget": ("repeat", ("--max-sequences", "6"), 1, 6, 1),
    "incomplete": ("untraced", (), 3, 0, 0),
}


def history_snapshot(directory):
    if {path.name for path in directory.iterdir()} != set(HISTORY):
        raise SystemExit("Unexpected files in the public history receipt")
    return {name: (directory / name).read_bytes() for name in HISTORY}


def check_triggers(run, command, generator, root):
    # The failure precedes the last request. Keep the suffix in every regression.
    path = ["north", "revoked", "north", "south", "other"]
    minimum = ["north", "north", "south"]
    for reason, (method, options, status, tested, unknown) in TRIGGERS.items():
        folder = root / reason
        folder.mkdir(parents=True)
        receipt, generated = folder / "receipt", folder / "generated"
        script = folder / "test_history.py"
        plain = (*command, "history", "--method", method, "--path", *path, "--json")
        search = (*plain, "--triggers", *options)
        raw = run(*search, "--test", script, "--out", receipt, expected=status)
        (folder / "search.json").write_text(raw, encoding="utf-8")
        saved = history_snapshot(receipt)
        verify = ("--verify", receipt / "history.json")
        original = json.loads(run(*plain, *verify, expected=status))
        if original != json.loads(saved["history.json"]) or run(*search, *verify, expected=status) != raw:
            raise SystemExit(f"Trigger search changed the original receipt or verification for {reason}")
        result = json.loads(raw)
        complete = reason == "complete"
        if (
            result["verdict"] != original["verdict"]
            or result["plan_sha256"] != original["plan_sha256"]
            or result["path"] != path
            or result["complete"] is not complete
            or (result["reason"], result["tested"], result["unknown"]) != (reason, tested, unknown)
            or result["minimal"] != ([minimum] if tested else [])
            or result["required"] != (minimum[:-1] if complete else None)
        ):
            raise SystemExit(f"Unexpected trigger evidence for {reason}")

        # Even the capped search proved one minimum. Only a complete search may add it.
        run(*generator, script, "--out", generated, expected=status)
        replay = history_snapshot(generated)
        if complete:
            exported = json.loads(replay["history.json"])["paths"]
            expected_paths = [row["path"] for row in original["paths"]] + [minimum]
            if [row["path"] for row in exported] != expected_paths:
                raise SystemExit("Expected the original paths followed by the minimal reproduction")
            run(*plain, "--path", *minimum, "--verify", generated / "history.json", expected=status)
            run(
                *search,
                "--verify",
                generated / "history.json",
                expected=2,
                error="Stored history report differs from evaluation",
            )
            fixed = folder / "fixed.py"
            fixed.write_text(
                script.read_text(encoding="utf-8").replace('METHOD = "repeat"', 'METHOD = "safe"'),
                encoding="utf-8",
            )
            run(*generator, fixed, "--check-only")
        elif replay != saved:
            raise SystemExit("Partial trigger evidence changed the exported regression plan")
        for verification in ((), verify):
            run(
                *search,
                *verification,
                "--test",
                receipt / "private.py",
                expected=2,
                error="Keep the test file outside the report directory",
            )
            if history_snapshot(receipt) != saved:
                raise SystemExit("Rejected private test changed an existing public receipt")


def check_history(run, command, generator, root):
    starter = root / "history"
    run(*command, "init", "--history", "--out", starter)
    script = starter / "test_rowprobe_history.py"
    run(*generator, script, "--check-only", "--lang", "zh", expected=1)
    run(*generator, script, "--out", starter / "script", expected=1)
    for method, status in (("safe", 0), ("shared", 1), ("untraced", 3)):
        folder = starter / method
        run(*command, "history", "--method", method, "--out", folder, expected=status)
        run(*command, "history", "--method", method, "--verify", folder / "history.json", expected=status)
        brief = run(*command, "explain", folder / "history.json", "--lang", "zh", expected=status)
        (folder / "brief.md").write_text(brief, encoding="utf-8")
    same_files(starter / "script", starter / "shared", HISTORY)
    check_triggers(run, command, generator, starter / "triggers")
    run(
        *command,
        "history",
        "--method",
        "repeat",
        "--path",
        "north",
        "north",
        "south",
        "--test",
        starter / "deep.py",
        "--out",
        starter / "deep",
        expected=1,
    )
    run(*generator, starter / "deep.py", "--out", starter / "deep-test", expected=1)
    same_files(starter / "deep", starter / "deep-test", HISTORY)
    run(
        *command,
        "history",
        "--method",
        "repeat",
        "--path",
        *"other north limited north other revoked south other".split(),
        "--shrink",
        "--out",
        starter / "original",
        "--test",
        starter / "focused.py",
        expected=1,
    )
    run(*generator, starter / "focused.py", "--out", starter / "focused", expected=1)
    run(
        *command,
        "history",
        "--verify",
        starter / "original/history.json",
        "--method",
        "repeat",
        "--path",
        *"other north limited north other revoked south other".split(),
        expected=1,
    )
    run(
        *command,
        "history",
        "--keys",
        ROOT / "examples/tenants.keys.json",
        "--prime",
        "other_tenant",
        "--edits",
        ROOT / "examples/tenants.edits.json",
        "--method",
        "shared",
        "--out",
        starter / "cached",
        "--test",
        starter / "cached.py",
        expected=1,
    )
    run(*generator, starter / "cached.py", "--out", starter / "cached-test", expected=1)
    same_files(starter / "cached", starter / "cached-test", HISTORY)
    run(
        *command,
        "coverage",
        ROOT / "experiments/histories/plan.json",
        "--vary",
        "office",
        "--extend",
        "repeat",
        "--budget",
        "24",
        "--out",
        starter / "extended.json",
    )
    inventory = run(*command, "coverage", starter / "shared/history.json", "--json")
    (starter / "coverage.json").write_text(inventory, encoding="utf-8")
    for flag, status in (((), 1), (("--fixed",), 0)):
        run(*generator, ROOT / "examples/cached_orders.py", *flag, expected=status)


def check_planner(run, command, root):
    folder = root / "planner"
    folder.mkdir()
    path = folder / "expanded.json"
    first = json.loads(run(*command, "schedule", "--budget", "40", "--json", "--out", path))
    if first["removed"] or not first["added"] or first["calls_per_pass"] != 40:
        raise SystemExit("Schedule did not retain and extend the original plan")
    second = json.loads(
        run(*command, "schedule", path, "--budget", "44", "--json", "--out", folder / "more.json")
    )
    if second["removed"] or not second["added"] or second["calls_per_pass"] > 44:
        raise SystemExit("Unexpected second expansion")
    custom = json.loads(
        run(
            *command,
            "schedule",
            "--budget",
            "22",
            "--require-path",
            "north",
            "revoked",
            "south",
            "--json",
            "--out",
            folder / "required.json",
        )
    )
    if (
        custom["required"] != [["north", "revoked", "south"]]
        or custom["required"][0] not in custom["added"]
    ):
        raise SystemExit("Required witness not retained")
    sample = ROOT / "examples" / "reply-pool.json"
    pairs = json.loads(run(*command, "pairs", sample, "--json", "--out", folder / "selection.json"))
    if (pairs["equal_pairs"], pairs["matched_pairs"], pairs["rotated_pairs"]) != (5, 3, 3):
        raise SystemExit("Unexpected pairing controls")


def check_workflow(run, command, generator, root):
    starter = root / "release"
    run(*command, "init", "--release", "--out", starter)
    run(*generator, starter / "generate.py")
    inputs = starter / "inputs"
    baseline = (inputs / "contract.json", inputs / "accepted.json")
    lock = starter / "approval.json"
    pinned = run(
        *command,
        "pin",
        *baseline,
        inputs / "accepted.surface.json",
        "--coverage",
        inputs / "coverage.json",
        "--out",
        lock,
    )
    digest = re.fullmatch(r"Approval SHA-256\s+([0-9a-f]{64})", pinned.strip())
    if not digest or "coverage" not in json.loads(lock.read_bytes()):
        raise SystemExit("Expected an approval with coverage and a SHA-256 fingerprint")
    for build, status in REVIEWS.items():
        args = (
            *command,
            "review",
            *baseline,
            inputs / f"{build}.json",
            "--surface",
            inputs / f"{build}.surface.json",
            "--lock",
            lock,
            "--expect-lock",
            digest[1],
            "--json",
        )
        out = root / build
        result = run(*args, "--out", out, expected=status)
        receipt = out / "review.json"
        brief = run(*command, "explain", receipt, "--lang", "zh", expected=status)
        (out / "brief.md").write_text(brief, encoding="utf-8")
        verified = run(*args, "--verify", receipt, expected=status)
        if result != verified or json.loads(result) != json.loads(receipt.read_bytes()):
            raise SystemExit(f"Review, saved evidence and verification disagree for {build}")
    scope = ROOT / "examples" / "scope"
    approved = scope / "approved.csv"
    empty = root / "empty.csv"
    empty.write_bytes(approved.read_bytes().splitlines(keepends=True)[0])
    for name, status in ACCESS.items():
        candidate = empty if name == "empty" else scope / f"{name}.csv"
        out = root / f"access-{name}"
        result = run(*command, "access", approved, candidate, "--json", "--out", out, expected=status)
        if json.loads(result) != json.loads((out / "access.json").read_bytes()):
            raise SystemExit(f"Access result and saved evidence disagree for {name}")


def verify(wheel, work):
    # The console script cannot use -I. Drop inherited source paths and pip install overrides.
    env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("PYTHON", "PIP_")) and key not in ("VIRTUAL_ENV", "__PYVENV_LAUNCHER__")
    }
    env.update(PIP_CONFIG_FILE=os.devnull, PYTHONDONTWRITEBYTECODE="1", PYTHONNOUSERSITE="1")

    def run(*args, expected=0, error=None):
        proc = subprocess.run(
            args, cwd=work, env=env, capture_output=True, text=True, check=False, timeout=120
        )
        stderr = f"rowprobekit: {error}\n" if error else ""
        if proc.returncode != expected or (expected and proc.stderr != stderr) or (error and proc.stdout):
            raise SystemExit(
                f"Expected exit {expected}, got {proc.returncode} for {subprocess.list2cmdline(args)}\n"
                f"{proc.stdout}{proc.stderr}"
            )
        return proc.stdout + proc.stderr

    host = (sys.executable, "-I", "-B")
    source = (*host, ROOT / "run.py")
    venv = work / "venv"
    scripts = venv / ("Scripts" if os.name == "nt" else "bin")
    python = (scripts / ("python.exe" if os.name == "nt" else "python"), "-I", "-B")
    cli = scripts / ("rowprobekit.exe" if os.name == "nt" else "rowprobekit")
    run(*host, "-m", "ensurepip", "--version")
    run(*host, "-m", "venv", venv)
    run(
        *python,
        "-m",
        "pip",
        "--isolated",
        "--require-virtualenv",
        "--disable-pip-version-check",
        "install",
        "--no-index",
        "--no-deps",
        "--no-cache-dir",
        wheel,
    )
    version = run(*source, "--version").strip()
    for command in (
        (*python, "-c", PROBE, venv),
        (*python, "-m", "rowprobekit", "--version"),
        (cli, "--version"),
    ):
        actual = run(*command).strip()
        if actual != version:
            raise SystemExit(f"Expected {version!r}, got {actual!r}")
    print(f"{version} · isolated wheel import, module and command verified")

    sample = run(*python, ROOT / "examples/revised_orders.py")
    if sample.splitlines() != ["same row pass", "lost version review", "cached fail", "refreshed pass"]:
        raise SystemExit("Unexpected installed ledger check")

    allocation = run(*python, ROOT / "examples/allocations.py")
    if allocation.splitlines() != ["split pass", "merge pass", "swap fail", "missing review"]:
        raise SystemExit("Unexpected installed allocation checks")
    print("  Split, merged, exchanged and unobserved allocation examples verified")

    audit = ROOT / "integrations/odoo_snapshots/audit.py"
    for case, mask, code in (("balanced", "none", 1), ("mixed", "A", 3), ("retry", "none", 0)):
        folder = work / case
        run(*host, "-S", audit, "--export", case, "--hide", mask, "--out", folder)
        docs = [folder / "policy.json", folder / "writer.json"]
        run(*host, "-S", audit, "--verify", *docs, expected=code)
        from_wheel = run(cli, "snapshots", *docs, "--json", expected=code)
        if from_wheel != run(*source, "snapshots", *docs, "--json", expected=code):
            raise SystemExit("Installed snapshot checker disagrees with checkout")
    print("  Edited, mixed and incomplete quotation exports verified (exits 0/1/3)")

    starter = work / "starter"
    run(cli, "init", "--out", starter)
    for folder in (starter, ROOT / "tests"):
        result = run(*python, "-m", "unittest", "discover", "-s", folder)
        count = re.search(r"Ran ([1-9]\d*) tests? in", result)
        if not count or "skipped=" in result:
            raise SystemExit(f"Expected a nonempty test suite with no skips in {folder}\n{result}")
        print(f"  {folder.name} · {count[1]} passed")

    source_generator = (*host, "-c", SOURCE_GENERATOR, ROOT / "src")
    for name, command, generator in (("source", source, source_generator), ("wheel", (cli,), python)):
        root = work / name
        check_history(run, command, generator, root)
        check_planner(run, command, root)
        check_workflow(run, command, generator, root)
        sqlite = root / "sqlite"
        run(*command, "init", "--sqlite", "--out", sqlite)
        test = sqlite / "test_rowprobe_sqlite.py"
        run(*generator, test, "--check-only", "--lang", "zh", expected=1)
        run(*generator, test, "--out", sqlite / "script", expected=1)
        for method, expected in (("exact", 0), ("filter", 1), ("unkeyed", 3)):
            run(*command, "query", "--method", method, "--out", sqlite / method, expected=expected)
        same_files(sqlite / "script", sqlite / "filter", REPORT)
        run(*command, "query", "--method", "companion", "--presence", "--out", sqlite / "peers", expected=1)
        run(*command, "query", "--method", "first", "--keep-all")
        run(
            *command,
            "query",
            "--method",
            "first",
            "--no-match",
            "--omit",
            "account",
            "--out",
            sqlite / "absent",
            expected=1,
        )
        run(
            *command,
            "query",
            ROOT / "examples/tenants.keys.json",
            "--edits",
            ROOT / "examples/tenants.edits.json",
            "--rotate",
            "--presence",
            "--no-match",
            "--method",
            "first",
            "--out",
            sqlite / "tenants",
            expected=1,
        )
        for folder, expected in (
            ("filter", 1),
            ("exact", 0),
            ("unkeyed", 3),
            ("peers", 1),
            ("absent", 1),
            ("tenants", 1),
        ):
            brief = run(
                *command, "explain", sqlite / folder / "report.json", "--limit", "1", expected=expected
            )
            (sqlite / folder / "brief.md").write_text(brief, encoding="utf-8")
        demo = root / "demo"
        run(*command, "demo", "--out", demo)
        for build, status in (("v2", 1), ("v2-fixed", 0)):
            run(
                *command,
                "check",
                demo / "contract.json",
                demo / "v1.json",
                demo / f"{build}.json",
                "--out",
                root / build,
                expected=status,
            )
    outputs = {
        "planner": ("expanded.json", "more.json", "selection.json"),
        "demo": DEMO + CAPTURES,
        "history": (
            "test_rowprobe_history.py",
            "deep.py",
            "focused.py",
            "cached.py",
            "extended.json",
            "coverage.json",
        ),
        **{f"history/{folder}": (*HISTORY, "brief.md") for folder in ("safe", "shared", "untraced")},
        **{
            f"history/{folder}": HISTORY
            for folder in ("script", "deep", "deep-test", "original", "focused", "cached", "cached-test")
        },
        "sqlite": ("test_rowprobe_sqlite.py",),
        **{
            f"sqlite/{folder}": REPORT if folder == "script" else (*REPORT, "brief.md")
            for folder in ("script", "exact", "filter", "unkeyed", "peers", "absent", "tenants")
        },
        "v2": REPORT,
        "v2-fixed": REPORT,
        "release": ("generate.py", "approval.json"),
        "release/inputs": (
            "contract.json",
            "coverage.json",
            *(build + ext for build in ("accepted", *REVIEWS) for ext in (".json", ".surface.json")),
        ),
        **dict.fromkeys(REVIEWS, (*REVIEW_FILES, "brief.md")),
        **{f"access-{name}": ACCESS_FILES for name in ACCESS},
    }
    for reason in TRIGGERS:
        folder = f"history/triggers/{reason}"
        outputs[folder] = ("search.json", "test_history.py")
        outputs[f"{folder}/receipt"] = outputs[f"{folder}/generated"] = HISTORY
    for folder, files in outputs.items():
        same_files(work / "source" / folder, work / "wheel" / folder, files)
    print("OK · complete, capped and inconclusive trigger searches, regression plans and receipt isolation")
    print("OK · cold and warm checks, standalone receipts, generated tests and briefs match")
    same_files(ROOT / "demo", work / "wheel" / "demo", DEMO)
    print("OK · demo, v2 (exit 1) and v2-fixed (exit 0) match source HTML, JSON and JUnit")
    print("OK · starter, pin with coverage, review, verify and access match source (exits 0/1/3)")
    run(*python, ROOT / "experiments/dropin/run.py", "--check")
    print("OK · SQLite examples, generated test, removal checks, briefs and isolated onboarding comparison")
    print("  HTML, JSON, JUnit, Markdown and CSV verified byte for byte")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path, help="Path to a rowprobekit wheel built from this checkout")
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - a checkout may run with the OS Python
        parser.error("Use Python 3.11 or newer with venv and ensurepip")
    wheel = args.wheel.expanduser().resolve()
    if not wheel.is_file() or not wheel.match("rowprobekit-*.whl"):
        parser.error(f"Expected a local rowprobekit-*.whl file: {wheel}")
    try:
        with TemporaryDirectory(prefix="rowprobekit-release-") as tmp:
            verify(wheel, Path(tmp))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise SystemExit(f"Release check failed: {exc}") from None


if __name__ == "__main__":
    main()

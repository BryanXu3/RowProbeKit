"""Run the portable, network-free checks. Optional suites use preinstalled dependencies."""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
ENV = {
    **os.environ,
    "PYTHONPATH": os.pathsep.join(map(str, (ROOT / "src", ROOT))),
    "PYTHONDONTWRITEBYTECODE": "1",
}


def run(*args, expected=0, timeout=120):
    proc = subprocess.run(
        [sys.executable, "-B", *(["-S"] if sys.flags.no_site else []), *args],
        env=ENV,
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=False,
        timeout=timeout,
    )
    if proc.returncode != expected:
        print(proc.stdout, file=sys.stderr)
        print(proc.stderr, file=sys.stderr)
        command = " ".join(map(str, args[:2]))
        raise SystemExit(f"Unexpected exit {proc.returncode}, expected {expected} for {command}")
    return proc.stdout, proc.stderr


def suite(folder, *, modules=(), timeout=120):
    relative_root = ["-t", "."] if (ROOT / folder / "__init__.py").is_file() else []
    tests = (
        [f"{folder.replace('/', '.')}.test_{name}" for name in modules]
        if modules
        else ["discover", "-s", folder, *relative_root, "-p", "test_*.py"]
    )
    _, output = run("-m", "unittest", *tests, timeout=timeout)
    count = re.search(r"Ran (\d+) tests? in", output)
    if not count or int(count[1]) == 0 or "skipped=" in output:
        print(output, file=sys.stderr)
        raise SystemExit(f"Not all requested tests ran for {folder}")
    if "Warning:" in output:
        for line in output.splitlines():
            if "Warning:" in line:
                print(line.strip(), file=sys.stderr)
    print(f"  {folder} · {count[1]} tests")
    return int(count[1])


def check_planning():
    output, _ = run("run.py", "schedule", "--budget", "22", "--json")
    plan = json.loads(output)
    if plan["calls_per_pass"] != 22 or not plan["added"] or plan["removed"]:
        raise SystemExit("Expected an extended 22-call schedule with all prior paths")
    output, _ = run("run.py", "pairs", "examples/reply-pool.json", "--json")
    pairs = json.loads(output)
    if (pairs["equal_pairs"], pairs["matched_pairs"], pairs["rotated_pairs"]) != (5, 3, 3):
        raise SystemExit("Unexpected reply-pool pairs or controls")
    print("  Schedule extension and equal-reply pairs verified")


def check_oscar_cases(root):
    # Each CLI starts Django once with its own in-memory shop.
    for code, replies_only, verdict, status, expected_origins in (
        ("v12", False, "pass", 0, {"match": 32}),
        ("v10", False, "fail", 1, {"match": 30, "different": 2}),
        ("v10", True, "pass", 0, {"off": 32}),
        ("v09", False, "review", 3, {"missing": 32}),
    ):
        out = root / f"oscar-{code}-{verdict}"
        flags = ["--outputs-only"] if replies_only else []
        run("-m", "integrations.oscar_orders", "--code", code, *flags, "--out", out, expected=status)
        receipt = out / "history.json"
        brief, _ = run("run.py", "explain", receipt, expected=status)
        report = json.loads(receipt.read_bytes())
        totals = report["summary"]["after"]["all"]
        origins = Counter(
            cell["origin"]
            for path in report["paths"]
            for attempt in path["after"]
            for cell in attempt
            if cell["reply"] == "match"
        )
        xml = ElementTree.parse(out / "junit.xml").getroot()
        html = (out / "index.html").read_text(encoding="utf-8")
        embedded = re.search(r'<script\b[^>]*\bid="data"[^>]*>(.*?)</script>', html, re.S)
        if (
            (report["after"], report["outputs_only"], report["verdict"]) != (code, replies_only, verdict)
            or report["summary"]["after"]["calls"] != 44
            or origins != expected_origins
            or brief != (out / "summary.md").read_text(encoding="utf-8")
            or xml.get("tests") != "14"
            or xml.get("failures") != str(totals["fail"])
            or xml.get("errors") != str(totals["review"])
            or not embedded
            or json.loads(embedded[1])["history"] != report
        ):
            raise SystemExit(f"Unexpected Oscar export for {code} ({verdict})")
    local = root / "trial with spaces"
    run("scripts/try_shop.py", "--out", local)
    details = json.loads((local / "run.json").read_bytes())
    if (details["calls"], details["selects"]) != (32, 30):
        raise SystemExit("Unexpected local trial workload")
    for key, code in (("amount", 0), ("source", 1), ("repair", 0), ("unknown", 3)):
        run("run.py", "explain", local / key / "history.json", expected=code)
    run("scripts/try_shop.py", "--out", local, expected=1)
    run("scripts/try_shop.py", "--verify", local)
    changed = local / "source" / "history.json"
    altered = changed.read_bytes().replace(b'"v01"', b'"v12"')
    if altered == changed.read_bytes():
        raise SystemExit("No test mutation applied")
    changed.write_bytes(altered)
    _, message = run("scripts/try_shop.py", "--verify", local, expected=1)
    if "复查未通过" not in message or changed.read_bytes() != altered:
        raise SystemExit("Changed receipt must be rejected without modifying it")
    run("-m", "integrations.oscar_commits", "--demo")
    run("-m", "integrations.oscar_page", "--demo")
    run("-m", "integrations.oscar_page.fields", "--demo")
    run("-m", "integrations.oscar_page.rollup", "--demo")
    old = ("-m", "integrations.oscar_orders", "--strategy", "pinned", "--code", "v13")
    run(*old)
    run(*old, "--require-path", "A2F", "B1F", expected=1)
    fields = ("-m", "integrations.oscar_page.fields", "--case")
    for method, verdict, code in (("batched", "fail", 1), ("lean", "pass", 0)):
        path = root / f"shop-columns-{method}.json"
        text, _ = run(*fields, method, "--json", "--out", path, expected=code)
        data = json.loads(text)
        if data != json.loads(path.read_bytes()) or data["verdict"] != verdict or data["pages"] != 181:
            raise SystemExit("Unexpected order column gate")
        run(*fields, method, "--verify", path, expected=code)
    run(*fields, "original", "--verify", root / "shop-columns-batched.json", expected=2)
    totals = ("-m", "integrations.oscar_page.rollup", "--case")
    for method, code in (("count", 1), ("history", 1), ("sum", 0)):
        path = root / f"shop-totals-{method}.json"
        output, _ = run(*totals, method, "--out", path, "--json", expected=code)
        record = json.loads(output)
        if record != json.loads(path.read_bytes()) or record["verdict"] != ("fail" if code else "pass"):
            raise SystemExit("Unexpected grouped count gate")
    run(*totals, "history", "--verify", root / "shop-totals-history.json", expected=1)
    run(*totals, "sum", "--verify", root / "shop-totals-count.json", expected=2)
    reads = ("-m", "integrations.oscar_reads", "--group", "matched", "--case")
    for mode, gate, status in (("mixed", "fail", 1), ("split", "pass", 0), ("amount", "review", 3)):
        path = root / f"read {mode}.json"
        output, _ = run(*reads, mode, "--out", path, "--json", expected=status)
        live = json.loads(output)
        if live["verdict"] != gate or live["pairs"] != 24 or live != json.loads(path.read_bytes()):
            raise SystemExit("Unexpected observed record decision")
    run(*reads, "mixed", "--verify", root / "read mixed.json", expected=1)
    run(*reads, "split", "--verify", root / "read mixed.json", expected=2)
    print("  Live Oscar controls, same-amount origin mismatch, missing evidence and exports verified")


def check_order_tables(*, oscar):
    modules = ["oscar_orders.permutations", "oscar_orders.conditional", "oscar_orders.retention"]
    if oscar:
        modules += [
            "oscar_orders.study",
            "oscar_orders.plans",
            "oscar_orders.traces",
            "oscar_orders.revisit",
            "oscar_orders.regression",
            "oscar_reads",
            "oscar_page",
            "oscar_page.fields",
            "oscar_page.rollup",
            "oscar_freshness.study",
            "oscar_freshness.delay",
            "oscar_commits",
            "oscar_commits.outbox",
        ]
    for module in modules:
        print(f"  Replaying {module} …", flush=True)
        run("-m", f"integrations.{module}", "--check", timeout=900)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exhaustive",
        action="store_true",
        help="Include the SQLite grid, all three-step histories, plan permutations and retention. "
        "With --oscar also replay the full order, freshness and transaction studies.",
    )
    parser.add_argument(
        "--oscar",
        action="store_true",
        help="Run local Django Oscar and cache tests (integrations/oscar_freshness/requirements.txt). "
        "Combine with --mcp for the Oscar SDK comparison.",
    )
    parser.add_argument("--mcp", action="store_true", help="Include the optional Python SDK integration")
    args = parser.parse_args()
    if sys.version_info < (3, 11):  # noqa: UP036 - a checkout may run with the OS Python
        raise SystemExit("Use Python 3.11 or newer")
    print(f"RowProbeKit · Python {sys.version.split()[0]}")
    folders = [
        "tests",
        "experiments/retail",
        "experiments/catalog",
        "experiments/sensitivity",
        "experiments/entitlements",
        "experiments/adoption",
        "experiments/dropin",
        "experiments/omissions",
        "experiments/histories",
    ]
    if args.mcp:
        folders += [
            "integrations/mcp_sdk",
            "integrations/catalog_mcp",
            "integrations/dispatch_mcp",
            "integrations/pickup_mcp",
            "integrations/history_mcp",
        ]
    count = sum(suite(folder) for folder in folders)
    portable = (
        "adapter",
        "case",
        "data",
        "pages",
        "conditional",
        "regression",
        "permutations",
        "plain",
        "variants",
        "revisit",
    )
    count += suite("integrations/oscar_orders", modules=() if args.oscar else portable)
    count += suite(
        "integrations/oscar_page",
        modules=() if args.oscar else ("contracts", "units", "rollup", "rollup_cost"),
    )
    count += suite("integrations/oscar_stdio", modules=() if args.oscar and args.mcp else ("projections",))
    count += suite("integrations/oscar_reads", modules=() if args.oscar else ("monitor", "evidence"))
    count += suite("integrations/oscar_commits", modules=() if args.oscar else ("slots", "study"))
    count += suite("integrations/odoo_sales", modules=("audit",))
    run("-I", "-S", "integrations/odoo_sales/audit.py", "--check")
    run("-I", "-S", "integrations/odoo_sales/run.py", "--check")
    count += suite("integrations/odoo_allocations", modules=("audit",))
    run("-I", "-S", "integrations/odoo_allocations/audit.py", "--check")
    run("-I", "-S", "integrations/odoo_allocations/run.py", "--check")
    count += suite("integrations/odoo_snapshots", modules=("audit",))
    run("-I", "-S", "integrations/odoo_snapshots/audit.py", "--check")
    run("-I", "-S", "integrations/odoo_snapshots/run.py", "--check")
    count += suite("integrations/drf_orders", modules=("audit",))
    run("-I", "-S", "integrations/drf_orders/audit.py", "--check")
    count += suite("integrations/drf_orders/latest", modules=("audit",))
    run("-I", "-S", "integrations/drf_orders/latest/audit.py", "--check")
    count += suite("integrations/drf_orders/windows", modules=("audit",))
    run("-I", "-S", "integrations/drf_orders/windows/audit.py", "--check")
    count += suite("integrations/drf_orders/ledger", modules=("audit",))
    run("-I", "-S", "integrations/drf_orders/ledger/audit.py", "--check")
    count += suite("integrations/oscar_page/amounts", modules=("verify", "coverage"))
    run("-I", "-S", "integrations/oscar_page/amounts/coverage_audit.py", "--check")
    if args.oscar:
        run("-I", "research/trigger_sets/visibility/run.py", "--check")
        count += suite("research/trigger_sets/visibility", modules=("visibility",))
        count += suite("integrations/django_visibility")
        run("-I", "integrations/django_visibility/sample.py")
        count += suite("integrations/oscar_visibility")
        count += suite("integrations/oscar_visibility/selection")
        count += suite("integrations/oscar_visibility/selection/single")
        count += suite("integrations/oscar_visibility/selection/cost")
        for module in ("native", "ledger", "coverage_native"):
            count += suite("integrations/oscar_page/amounts", modules=(module,))
        run("-I", "integrations/oscar_page/amounts/run.py", "--check")
        run("-I", "integrations/oscar_page/amounts/ledger_study.py", "--check")
        run("-I", "integrations/oscar_page/amounts/coverage_study.py", "--check")
        run("-I", "integrations/oscar_visibility/selection/single/run.py", "--check")
        run("-I", "integrations/oscar_visibility/selection/run.py", "--check")
        run("-I", "integrations/oscar_visibility/run.py", "--with-rows", "--check")
        for mode, expected in (("fresh", 0), ("reuse-count", 1), ("unknown", 3)):
            run("examples/django_visibility.py", mode, expected=expected)
        print("  Django QuerySet, Oscar order rows, independent probes and statement controls verified")
        count += suite("integrations/oscar_freshness")
        if args.mcp:
            # The live SDK test runs --check and verifies every session and database read.
            count += suite("integrations/oscar_mcp", timeout=600)
            run("-m", "integrations.oscar_stdio", "--check" if args.exhaustive else "--demo", timeout=240)
            print("  MCP stdio subprocess, responses, private counters and shutdown verified")
    check_planning()
    run("scripts/render.py", "--check")
    run("scripts/check_guide_markdown.py")
    run("-m", "experiments.histories.runner", "--check", *([] if args.exhaustive else ["--quick"]))
    run("-m", "experiments.histories.verify_service")
    run("-m", "experiments.histories.followup", "--check")
    for method, status in (
        ("shared", 1),
        ("projection", 1),
        ("repeat", 1),
        ("late", 1),
        ("untraced", 3),
        ("safe", 0),
    ):
        run("run.py", "history", "--method", method, expected=status)
    run("run.py", "history", "--method", "repeat", "--depth", "2")
    run("run.py", "history", "--method", "repeat", "--depth", "3", expected=1)
    run("run.py", "history", "--path", "north", "south", "--outputs-only")
    for script in (
        "examples/pair.py",
        "examples/sqlite_lookup.py",
        "examples/sqlite_service.py",
        "examples/grants.py",
        "examples/visible_orders.py",
        "examples/revised_orders.py",
        "examples/allocations.py",
        "examples/order_sweep.py",
        "experiments/retail/replay.py",
    ):
        run(script)
    run("experiments/catalog/replay.py", "--check")
    for mode, status in (
        ("extra-row", 1),
        ("reject-all", 1),
        ("no-trace", 3),
        ("unavailable", 3),
        ("correct", 0),
    ):
        run("examples/stock.py", mode, expected=status)
    run("examples/stock.py", "extra-row", "--outputs-only")
    run("run.py", "keys", "examples/pickup.keys.json", "--omit", "ticket", expected=3)
    for script in ("replay", "followup", "after"):
        run("-m", f"experiments.adoption.{script}", "--check")
    run("-m", "experiments.omissions.study", "--check", *(["--sqlite"] if args.exhaustive else []))
    for program in ("run", "presence"):
        run("-m", f"experiments.dropin.{program}", "--check")
    for method, expected in (
        ("filter", 1),
        ("first", 1),
        ("exact", 0),
        ("unkeyed", 3),
        ("late", 1),
        ("companion", 0),
    ):
        run("run.py", "query", "--method", method, expected=expected)
    run("run.py", "query", "--method", "companion", "--presence", expected=1)
    run("run.py", "query", "--keep-all")
    run("run.py", "query", "--method", "first", "--omit", "account")
    run("run.py", "query", "--method", "first", "--omit", "account", "--no-match", expected=1)
    run("run.py", "query", "--method", "exact", "--no-match")
    tenant = ("run.py", "query", "examples/tenants.keys.json", "--edits", "examples/tenants.edits.json")
    run(*tenant, "--method", "first", "--presence", "--no-match")
    for method, status in (("first", 1), ("filter", 1), ("exact", 0)):
        run(*tenant, "--method", method, "--presence", "--no-match", "--rotate", expected=status)
    run("-m", "experiments.entitlements.replay", "--check")
    run("-m", "experiments.entitlements.followup", "--check")
    run("-m", "experiments.entitlements.universe", "--check")
    for mode, status in (("roles-merged", 1), ("reviewer-lost", 1), ("grant-fixed", 0)):
        run("-m", "experiments.entitlements.showcase", mode, expected=status)
    run("run.py", "access", "examples/scope/approved.csv", "examples/scope/candidate.csv", expected=1)
    run(
        "run.py",
        "access",
        "examples/scope/approved.zh.csv",
        "examples/scope/candidate.zh.csv",
        "--aliases",
        expected=1,
    )
    print("  Portable examples, CSV decisions, reports, workbench and reading guide verified")
    with TemporaryDirectory() as output:
        root = Path(output)
        if args.oscar:
            check_oscar_cases(root)
        saved = root / "sequence"
        run("run.py", "history", "--out", saved, expected=1)
        run("run.py", "history", "--verify", saved / "history.json", expected=1)
        run("run.py", "explain", saved / "history.json", "--lang", "zh", expected=1)
        run("run.py", "init", "--history", "--out", root / "history-test")
        run(root / "history-test/test_rowprobe_history.py", "--check-only", expected=1)
        for method, actual, status in (("shared", "ambient", 1), ("safe", "explicit", 0)):
            run(
                "examples/cached_orders.py",
                *(["--fixed"] if status == 0 else []),
                "--out",
                root / actual,
                expected=status,
            )
            run(
                "run.py",
                "history",
                "--keys",
                "examples/tenants.keys.json",
                "--prime",
                "other_tenant",
                "--edits",
                "examples/tenants.edits.json",
                "--method",
                method,
                "--out",
                root / method,
                expected=status,
            )
            exercise, example = (
                json.loads((root / key / "history.json").read_bytes()) for key in (method, actual)
            )
            if {**exercise, "after": actual} != example:
                raise SystemExit("The lru_cache example disagrees with its SQLite exercise")
        run(
            "run.py",
            "history",
            "--method",
            "repeat",
            "--path",
            *"other north limited north other revoked south other".split(),
            "--shrink",
            "--test",
            root / "short.py",
            expected=1,
        )
        run(root / "short.py", "--out", root / "short", expected=1)
        short = json.loads((root / "short/history.json").read_bytes())
        if short["summary"]["paths"] != 3 or short["summary"]["scheduled"] != 10:
            raise SystemExit("Unexpected coverage in the shortened test")
        print("  Sequence reduction and the lru_cache repair verified")
        private, office, lock = root / "inputs", root / "office", root / "inputs.lock.json"
        for variant in ("short", "ref"):
            run("-m", "experiments.histories.case", variant)
        run("-m", "experiments.histories.case", "office", "--private", private, expected=1)
        history = ("run.py", "history", *(private / f"{name}.json" for name in ("plan", "before", "after")))
        run(*history, "--out", office, "--write-lock", lock, expected=1)
        run(*history, "--verify", office / "history.json", "--expect-lock", lock, expected=1)
        run("run.py", "coverage", office / "history.json")
        run(
            "run.py",
            "coverage",
            "experiments/histories/plan.json",
            "--vary",
            "office",
            "--extend",
            "repeat",
            "--budget",
            "24",
            "--out",
            root / "extended.json",
        )
        if json.loads((root / "extended.json").read_bytes()) != json.loads(
            (private / "plan.json").read_bytes()
        ):
            raise SystemExit("The c09 replay and CLI expansion schedules differ")
        print("  Post-hoc controls, prefix inventory and input lock verified")
        replay = root / "demo"
        run("run.py", "demo", "--out", replay)
        for target, expect in (("v2", 1), ("v2-fixed", 0)):
            run(
                "run.py",
                "check",
                replay / "contract.json",
                replay / "v1.json",
                replay / (target + ".json"),
                "--out",
                root / target,
                expected=expect,
            )
            brief, _ = run(
                "run.py", "explain", root / target / "report.json", "--lang", "zh", expected=expect
            )
            if not brief.startswith("### RowProbeKit") or ("FAIL" if expect else "PASS") not in brief:
                raise SystemExit("Unexpected brief for a generated report")
        run("run.py", "explain", replay / "v1.json", expected=2)
        if args.mcp:
            run("-m", "integrations.history_mcp", "--check")
            run(
                "-m",
                "integrations.history_mcp",
                "--method",
                "shared",
                "--out",
                root / "mcp-history",
                expected=1,
            )
            if (root / "mcp-history/history.json").read_bytes() != (saved / "history.json").read_bytes():
                raise SystemExit("MCP sequence receipt differs from the synchronous comparison")
            run("scripts/dispatch_reviews.py", "--check")
            run("scripts/pickup_reviews.py", "--check")
            run("-m", "integrations.pickup_mcp", "--check")
            run("-m", "integrations.mcp_sdk", "--control", "--out", root / "control")
            run("-m", "integrations.mcp_sdk", "--out", root / "candidate", expected=1)
            run("-m", "integrations.catalog_mcp.run", "--check")
            run("scripts/mcp_reports.py", "--check")
    if args.exhaustive:
        check_order_tables(oscar=args.oscar)
    print(f"OK · {count} tests plus checked replays and expected release decisions")


if __name__ == "__main__":
    main()

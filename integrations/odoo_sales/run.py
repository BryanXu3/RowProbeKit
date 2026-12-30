"""Replay both local Sales passes, or rescore the public archive with RowProbeKit."""

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_sales import audit  # noqa: E402
from integrations.odoo_sales.design import HERE  # noqa: E402
from integrations.odoo_sales.score import score  # noqa: E402


def replay(source, work):
    runs = []
    for direction in ("forward", "reverse"):
        start = time.perf_counter()
        raw = subprocess.check_output(
            [
                sys.executable,
                "-IB",
                HERE / "native.py",
                "--source",
                source,
                "--work",
                work,
                "--direction",
                direction,
            ]
        )
        runs.append(json.loads(raw, object_pairs_hook=audit.unique))
        print(f"{direction} · {time.perf_counter() - start:.2f}s", file=sys.stderr)
    return {
        "format": "rowprobekit/odoo-observations-v1",
        "odoo": "18.0-20261229",
        "postgres": "17.12",
        "runs": runs,
    }


def save(folder, observations, results):
    folder.mkdir()
    for name, data in (("observations", observations), ("results", results)):
        (folder / f"{name}.json").write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    js = "const salesEvidence = " + json.dumps(results, separators=(",", ":")) + ";\n"
    (folder / "evidence.js").write_text(js, encoding="utf-8")
    audit.checked(folder)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--source", type=Path, help="Trusted, extracted Odoo 18.0.post20261229 distribution"
    )
    parser.add_argument(
        "--work", type=Path, help="Existing short directory for disposable PostgreSQL clusters"
    )
    option = parser.add_mutually_exclusive_group(required=True)
    option.add_argument("--check", action="store_true", help="Compare with all archived outputs")
    option.add_argument("--out", type=Path, help="New folder for an independently checked native capture")
    args = parser.parse_args()
    if bool(args.source) != bool(args.work) or (args.out and not args.source):
        parser.error("Use --source and --work together for a native replay. --out requires both.")
    if args.source and not args.work.is_dir():
        parser.error("Expected a working directory")
    observed = replay(args.source, args.work) if args.source else audit.read(HERE / "observations.json")
    results = score(observed["runs"])
    audit.check_data(observed, results)
    if args.out:
        save(args.out, observed, results)
    else:
        audit.same(results, audit.checked(), "recomputed checks")
        audit.same(observed, audit.read(HERE / "observations.json"), "replayed events")
    for name, case in results["cases"].items():
        print(name, json.dumps(case["totals"]))


if __name__ == "__main__":
    main()

"""Turn redacted RowProbeKit reports from one fixed schedule into a solver matrix."""

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1] / "src")]


def convert(reports, level):
    """Validate every receipt and preserve each cold control as a mandatory row."""
    from solver import FORMAT, Matrix, check

    from rowprobekit import validate_history
    from rowprobekit.history_report import cell_status

    matrix = {"format": FORMAT, "level": level, "faults": [], "clean": [], "gaps": [], "paths": []}
    expected = None
    digits = {"pass": "0", "fail": "1", "review": "?"}
    for role, report in reports:
        check(role in ("faults", "clean", "gaps"), "Unknown candidate role")
        validate_history(report)
        check(not report["outputs_only"], "Expected reply-and-origin evidence")
        paths = [item["path"] for item in report["paths"]]
        identity = (report["before"], report["plan_sha256"], report["steps"], report["suite"], paths)
        if expected is None:
            expected = identity
            matrix["paths"] = [{"steps": p, "required": len(p) == 1, "verdicts": {}} for p in paths]
        check(identity == expected, "Reports use different references, plans or schedules")
        name = report["after"]
        matrix[role].append(name)
        for item, row in zip(report["paths"], matrix["paths"], strict=True):
            for side in ("before", "after"):
                first, second = item[side]
                check(first == second, f"{name}: nondeterministic {side} report")
                check(
                    not any(c["reply"] in {"missing_call", "unavailable", "skipped"} for c in first),
                    f"{name}: incomplete replay",
                )
            check(all(cell_status(c) == "pass" for c in item["before"][0]), f"{name}: bad reference")
            values = "".join(digits[cell_status(c)] for c in item["after"][0])
            row["verdicts"][name] = values if level == "step" else digits[item["gate"]]
    Matrix.parse(matrix)
    return matrix


def main():
    from solver import load

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--level", choices=("path", "step"), default="path")
    parser.add_argument(
        "--fault", action="append", type=Path, required=True, help="one known faulty version"
    )
    parser.add_argument("--clean", action="append", type=Path, default=[])
    parser.add_argument("--gap", action="append", type=Path, default=[])
    args = parser.parse_args()
    groups = (("faults", args.fault), ("clean", args.clean), ("gaps", args.gap))
    try:
        data = convert(((role, load(p)) for role, files in groups for p in files), args.level)
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()

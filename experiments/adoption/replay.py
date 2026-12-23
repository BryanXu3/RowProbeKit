"""Re-evaluate two frozen adapters on the same local, synthetic service outputs."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import sys
from collections import Counter
from copy import deepcopy
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = HERE / "frozen.json"
RESULT = HERE / "results.json"


def lines(file: Path) -> int:
    """Non-empty physical source lines excluding module docstring and comments."""
    code = file.read_text(encoding="utf-8")
    tree = ast.parse(code)
    ignored = set()
    if ast.get_docstring(tree):
        header = tree.body[0]
        ignored.update(range(header.lineno, header.end_lineno + 1))
    return sum(
        1
        for i, s in enumerate(code.splitlines(), 1)
        if i not in ignored and s.strip() and not s.lstrip().startswith("#")
    )


def _freeze(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _components():
    files = json.loads(FROZEN.read_bytes())
    for key, wanted in files.items():
        if hashlib.sha256((HERE / key).read_bytes()).hexdigest() != wanted:
            raise RuntimeError(
                "The controlled exercise changed. Preserve the original and run a new study."
            )
    # Both independent programs are trusted, local, reviewed Python files. They
    # may import the public module by its short name when run from their folder.
    sys.path.insert(0, str(HERE))
    try:
        import kit
        import plain
        from protocol import plan
        from versions import observe
    finally:
        sys.path.pop(0)
    return plan, observe, {"plain": plain.score, "kit": kit.score}


def _apply(score, policy, baseline, current, reverse):
    inputs = deepcopy((policy, baseline, current))
    if reverse:
        for snapshot in inputs[1:]:
            snapshot["calls"].reverse()
            snapshot["rights"].reverse()
    original = _freeze(inputs)
    try:
        answer = score(*inputs)
    except Exception as error:  # noqa: BLE001 - record evaluator failure, never input values
        return {"decision": "error", "locations": [], "exception": type(error).__name__}
    if _freeze(inputs) != original:
        raise ValueError("Evaluator modified inputs")
    if (
        type(answer) is not dict
        or set(answer) != {"decision", "locations"}
        or answer["decision"] not in ("pass", "fail", "review")
        or not isinstance(answer["locations"], list)
        or answer["locations"] != sorted(set(answer["locations"]))
    ):
        raise ValueError("Unexpected evaluator output")
    return answer


def run():
    plan, observe, graders = _components()
    policy = plan()
    lock = _freeze(policy)
    reference = observe(deepcopy(policy), "accepted")
    truth = json.loads((HERE / "truth.json").read_bytes())
    results = {}
    for build, expected in sorted(truth.items()):
        current = observe(deepcopy(policy), build)
        if current["build"] != build or reference["build"] != "accepted":
            raise ValueError("Incorrect build ID")
        wanted = {k: expected[k] for k in ("decision", "locations")}
        values = {}
        for key, score in graders.items():
            actual = _apply(score, policy, reference, current, False)
            repeated = _apply(score, policy, reference, current, True)
            values[key] = {
                "decision": actual["decision"],
                "exact": actual == wanted,
                "locations": actual["locations"],
                "order_invariant": actual == repeated,
            }
            if actual.get("exception"):
                values[key]["exception"] = actual["exception"]
        results[build] = {
            "expected": wanted,
            "calls": len(current["calls"]),
            "outside": expected["outside"],
            "input_sha256": hashlib.sha256(_freeze(current)).hexdigest(),
            **values,
        }
    if lock != _freeze(policy):
        raise ValueError("Input plan changed")
    eligible = [v for v in results.values() if not v["outside"]]
    summary = {
        key: {
            "decisions": sum(r[key]["decision"] == r["expected"]["decision"] for r in eligible),
            "exact": sum(r[key]["exact"] for r in eligible),
            "order_invariant": sum(r[key]["order_invariant"] for r in eligible),
            "lines": lines(HERE / f"{key}.py"),
        }
        for key in graders
    }
    return {
        "plan_sha256": hashlib.sha256(lock).hexdigest(),
        "baseline_sha256": hashlib.sha256(_freeze(reference)).hexdigest(),
        "expected_calls": 2 * sum(len(c["worlds"]) for c in policy["cases"]),
        "eligible": len(eligible),
        "categories": dict(Counter(v["expected"]["decision"] for v in eligible)),
        "outside": len(results) - len(eligible),
        "summary": summary,
        "builds": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument(
        "--record", action="store_true", help="Write the first outcome. Refuses to replace a file."
    )
    args = parser.parse_args()
    data = run()
    if args.record:
        with RESULT.open("x", encoding="utf-8") as out:
            json.dump(data, out, ensure_ascii=False, indent=2, sort_keys=True)
            out.write("\n")
    if args.check and _freeze(json.loads(RESULT.read_bytes())) != _freeze(data):
        raise SystemExit("Stored first results differ from replay. Review both versions.")
    print(json.dumps({k: v for k, v in data.items() if k != "builds"}, indent=2))
    for key, item in data["builds"].items():
        if item["outside"] or any(
            not item[name]["exact"] or not item[name]["order_invariant"] for name in ("plain", "kit")
        ):
            print(key, item)


if __name__ == "__main__":
    main()

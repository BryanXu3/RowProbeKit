"""Audit one known missing verdict in an offline per-call measurement matrix.

A single-file standard-library tool. No implementation under test is imported or executed.
"""

import argparse
import json
import re
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

FORMAT = "missing-verdict/suite-v1"
CLEAN = "<all-pass>"
ID = re.compile(r"[A-Za-z0-9_.-]{1,80}")
MAX_BYTES = 16 * 1024 * 1024


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_fields(pairs):
    require(len(pairs) == len(dict(pairs)), "Repeated JSON key")
    return dict(pairs)


def read(path):
    with Path(path).open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    require(len(data) <= MAX_BYTES, "File exceeds 16 MiB")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)


def identifiers(group):
    return type(group) is list and all(type(code) is str and ID.fullmatch(code) for code in group)


def validate(data):
    fields = {"format", "faults", "clean", "gaps", "paths", "signatures"}
    require(type(data) is dict and set(data) == fields, "Missing or unexpected suite fields")
    require(data["format"] == FORMAT, "Unsupported suite format")
    for group in ("faults", "clean", "gaps"):
        require(identifiers(data[group]), f"Invalid {group}")
    codes = data["faults"] + data["clean"] + data["gaps"]
    require(1 <= len(data["faults"]) <= 64 and len(codes) <= 128, "Expected 1–64 faults and ≤128 columns")
    require(len(set(codes)) == len(codes), "Duplicate column across roles")
    paths = data["paths"]
    require(type(paths) is list and paths and all(identifiers(p) and p for p in paths), "Invalid paths")
    calls = sum(map(len, paths))
    require(calls <= 6144, "Expected at most 6144 calls")
    cells = data["signatures"]
    require(type(cells) is dict and set(cells) == set(codes), "Incomplete or extra columns")
    for name, bits in cells.items():
        alphabet = "0" if name in data["clean"] else "0?" if name in data["gaps"] else "01?"
        require(
            type(bits) is str and len(bits) == calls and set(bits) <= set(alphabet),
            f"{name} requires {calls} verdicts from {alphabet!r}",
        )
    return calls


def from_matrix(matrix, selection=None):
    """Optionally restrict a step matrix to a preselected sequence of its rows."""
    fields = {"format", "level", "faults", "clean", "gaps", "paths"}
    require(type(matrix) is dict and set(matrix) == fields, "Unexpected matrix fields")
    require(
        matrix["format"] == "minimum-replay/matrix-v1" and matrix["level"] == "step",
        "Expected a per-step minimum-replay matrix",
    )
    groups = {key: matrix[key] for key in ("faults", "clean", "gaps")}
    require(all(identifiers(v) for v in groups.values()), "Invalid role names")
    require(type(matrix["paths"]) is list and matrix["paths"], "Missing rows")
    rows, required = {}, set()
    for item in matrix["paths"]:
        require(type(item) is dict and set(item) == {"steps", "verdicts", "required"}, "Invalid row")
        require(type(item["required"]) is bool and identifiers(item["steps"]), "Invalid row metadata")
        validate({"format": FORMAT, **groups, "paths": [item["steps"]], "signatures": item["verdicts"]})
        key = tuple(item["steps"])
        require(key not in rows, "Duplicate measured path")
        rows[key] = item["verdicts"]
        if item["required"]:
            required.add(key)
    if selection is None:
        order = list(rows)
    else:
        require(type(selection) is dict and selection.get("level") == "step", "Expected a step selection")
        paths = selection.get("paths")
        require(type(paths) is list and all(identifiers(p) for p in paths), "Invalid selected paths")
        order = [tuple(path) for path in paths]
        require(required <= set(order) <= rows.keys(), "Missing required path or unknown selection")
    require(sum(map(len, order)) <= 6144, "Selection exceeds 6144 calls")
    values = {name: "".join(rows[p][name] for p in order) for names in groups.values() for name in names}
    data = {"format": FORMAT, **groups, "paths": [list(p) for p in order], "signatures": values}
    validate(data)
    if selection is not None:
        require(selection.get("signatures") == values, "Selected signature differs from measurements")
    return data


def score(faults, missed, unresolved):
    count = len(faults)
    return {
        "detected": count - len(missed),
        "separated": count * (count - 1) // 2 - len(unresolved),
        "missed": missed,
        "unresolved": unresolved,
        "safe": not missed and not unresolved,
    }


def evaluate(data):
    """Only a pair with exactly one known disagreement can lose it after a single erasure."""
    calls = validate(data)
    faults = data["faults"]
    signatures = {CLEAN: "0" * calls, **data["signatures"]}
    histogram, fragile, shared = Counter(), [], defaultdict(list)
    for left, right in combinations([CLEAN, *faults], 2):
        positions = [
            i
            for i, (a, b) in enumerate(zip(signatures[left], signatures[right], strict=True), 1)
            if (a, b) in (("0", "1"), ("1", "0"))
        ]
        histogram[len(positions)] += 1
        if len(positions) <= 1:
            fragile.append({"pair": [left, right], "witnesses": positions})
            shared[positions[0] if positions else 0].append([left, right])

    def verdict(position=0):
        lost = shared[0] + (shared.get(position, []) if position else [])
        return score(
            faults, [b for a, b in lost if a == CLEAN], [pair for pair in lost if pair[0] != CLEAN]
        )

    original = verdict()
    erasures = []
    for session, path in enumerate(data["paths"], 1):
        for step, request in enumerate(path, 1):
            position = len(erasures) + 1
            erasures.append(
                {
                    "position": position,
                    "session": session,
                    "step": step,
                    "request": request,
                    **(verdict(position) if position in shared else original),
                }
            )
    unsafe = [e["position"] for e in erasures if not e["safe"]]
    minimum = min(histogram)
    return {
        "summary": {
            "calls": calls,
            "sessions": len(data["paths"]),
            "faults": len(faults),
            "fault_pairs": len(faults) * (len(faults) - 1) // 2,
            "minimum_distance": minimum,
            "guaranteed_erasures": minimum - 1 if minimum else None,
            "safe_positions": calls - len(unsafe),
            "unsafe_positions": unsafe,
            "worst_detected": min(e["detected"] for e in erasures),
            "worst_separated": min(e["separated"] for e in erasures),
            "preserves_all": not unsafe,
        },
        "baseline": original,
        "distance_histogram": {str(k): n for k, n in sorted(histogram.items())},
        "fragile_pairs": fragile,
        "erasures": erasures,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("input", type=Path, help="a suite or a per-step minimum-replay matrix")
    parser.add_argument("--selection", type=Path, help="restrict a step matrix to a solver result")
    parser.add_argument("--plan", help="select a named plan from the published results.json")
    view = parser.add_mutually_exclusive_group()
    view.add_argument("--all", action="store_true", help="show every erasure, including harmless ones")
    view.add_argument("--position", type=int, help="show just one erased call, numbered from 1")
    parser.add_argument("--require-safe", action="store_true", help="exit 1 if any erasure is unsafe")
    args = parser.parse_args(argv)
    try:
        data = read(args.input)
        require(type(data) is dict, "Expected a JSON object")
        if args.plan:
            require(not args.selection, "Choose either --plan or --selection")
            plans = data.get("plans")
            require(type(plans) is dict and args.plan in plans, "Unknown plan")
            plan = plans[args.plan]
            require(type(plan) is dict and "paths" in plan and "signatures" in plan, "Invalid plan")
            data = {
                "format": FORMAT,
                "paths": plan["paths"],
                "signatures": plan["signatures"],
                **{key: data.get(key) for key in ("faults", "clean", "gaps")},
            }
        elif data.get("format") == "minimum-replay/matrix-v1":
            requested = read(args.selection) if args.selection else None
            require(args.selection is None or type(requested) is dict, "Invalid solver result")
            data = from_matrix(data, requested)
        else:
            require(not args.selection, "--selection needs a per-step matrix")
        result = evaluate(data)
        unsafe = not result["summary"]["preserves_all"]
        if args.position is not None:
            require(1 <= args.position <= len(result["erasures"]), "Erasure position out of range")
            result = result["erasures"][args.position - 1]
        elif not args.all:
            del result["erasures"]
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return int(args.require_safe and unsafe)


if __name__ == "__main__":
    raise SystemExit(main())

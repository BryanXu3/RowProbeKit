"""Select reset-delimited regression paths from a premeasured verdict matrix.

No code from a measured system is loaded. Only Python's standard library is required.
"""

import argparse
import json
import re
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path

FORMAT = "minimum-replay/matrix-v1"
MAX_BYTES = 16 * 1024 * 1024
ID = re.compile(r"[A-Za-z0-9_.-]{1,80}")
STATES = 100_000
WORK = 5_000_000


def check(condition, message):
    if not condition:
        raise ValueError(message)


def unique(items):
    output = dict(items)
    check(len(items) == len(output), "Duplicate JSON key")
    return output


def load(path):
    with Path(path).open("rb") as source:
        data = source.read(MAX_BYTES + 1)
    check(len(data) <= MAX_BYTES, "Input exceeds 16 MiB")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def names(values, label):
    check(
        type(values) is list and all(type(x) is str and ID.fullmatch(x) for x in values),
        f"{label} must be an array of identifiers",
    )
    return tuple(values)


@dataclass(frozen=True)
class Row:
    steps: tuple[str, ...]
    verdicts: tuple[str, ...]
    required: bool

    @property
    def key(self):
        return len(self.steps), self.steps


@dataclass(frozen=True)
class Matrix:
    level: str
    faults: tuple[str, ...]
    clean: tuple[str, ...]
    gaps: tuple[str, ...]
    rows: tuple[Row, ...]

    @property
    def columns(self):
        return self.faults + self.clean + self.gaps

    @classmethod
    def parse(cls, data):
        keys = {"format", "level", "faults", "clean", "gaps", "paths"}
        check(type(data) is dict and set(data) == keys, "Unexpected or missing matrix fields")
        check(data["format"] == FORMAT and data["level"] in ("path", "step"), "Unknown format or level")
        faults, clean, gaps = (names(data[key], key) for key in ("faults", "clean", "gaps"))
        columns = faults + clean + gaps
        check(1 <= len(faults) <= 64 and len(columns) <= 128, "Expected 1–64 faults and ≤128 columns")
        check(len(set(columns)) == len(columns), "Column names must be unique across roles")
        paths = data["paths"]
        check(type(paths) is list and 0 < len(paths) <= 100_000, "Expected 1–100000 measured paths")
        seen, rows = set(), []
        for i, item in enumerate(paths):
            prefix = f"paths[{i}]"
            fields = {"steps", "required", "verdicts"}
            check(type(item) is dict and set(item) == fields, f"{prefix}: expected {sorted(fields)}")
            steps = names(item["steps"], prefix)
            check(1 <= len(steps) <= 4096 and steps not in seen, f"{prefix}: invalid or duplicate path")
            seen.add(steps)
            check(type(item["required"]) is bool, f"{prefix}: required must be a boolean")
            cells = item["verdicts"]
            check(
                type(cells) is dict and set(cells) == set(columns), f"{prefix}: incomplete or extra columns"
            )
            width = len(steps) if data["level"] == "step" else 1
            for code, value in cells.items():
                allowed = "0" if code in clean else "0?" if code in gaps else "01?"
                check(
                    type(value) is str and len(value) == width and set(value) <= set(allowed),
                    f"{prefix}.{code}: expected {width} character(s) from {allowed!r}",
                )
            rows.append(Row(steps, tuple(cells[k] for k in columns), item["required"]))
        return cls(data["level"], faults, clean, gaps, tuple(rows))


def obligations(verdicts, n, goal):
    """One bit per detection, then one per unordered pair with a known opposite outcome."""
    values = verdicts[:n]
    mask = sum(1 << i for i, cell in enumerate(values) if "1" in cell)
    if goal == "diagnose":
        for index, (a, b) in enumerate(combinations(values, 2), n):
            if any(x != y and "?" not in (x, y) for x, y in zip(a, b, strict=True)):
                mask |= 1 << index
    return mask


def describe(matrix, rows, reset_cost=0):
    """Report actual observations, including inconclusive cells and unresolved pairs."""
    signatures = {k: "".join(row.verdicts[i] for row in rows) for i, k in enumerate(matrix.columns)}
    missed = [code for code in matrix.faults if "1" not in signatures[code]]
    unresolved = []
    for a, b in combinations(matrix.faults, 2):
        if not any({x, y} == {"0", "1"} for x, y in zip(signatures[a], signatures[b], strict=True)):
            unresolved.append([a, b])
    n = len(matrix.faults)
    calls = sum(len(row.steps) for row in rows)
    return {
        "calls": calls,
        "sessions": len(rows),
        "cost": calls + reset_cost * len(rows),
        "paths": [list(row.steps) for row in rows],
        "signatures": signatures,
        "detected": n - len(missed),
        "missed": missed,
        "separated": n * (n - 1) // 2 - len(unresolved),
        "unresolved": unresolved,
        "reviews": [code for code, signature in signatures.items() if "?" in signature],
    }


@dataclass
class Search:
    matrix: Matrix
    goal: str
    reset_cost: int
    cap: int | None
    required: tuple[Row, ...]
    options: tuple[tuple[Row, int], ...]
    states: dict[int, tuple[int, int, tuple[int, ...]]]
    transitions: int

    def best(self, budget=None):
        check(budget is None or type(budget) is int and budget >= 0, "Invalid budget")
        if self.cap is not None:
            budget = self.cap if budget is None else budget
            check(budget <= self.cap, "Budget exceeds the computed frontier")
        n = len(self.matrix.faults)

        def priority(item):
            mask, choice = item
            return -(mask & ((1 << n) - 1)).bit_count(), -(mask >> n).bit_count(), choice

        eligible = [item for item in self.states.items() if budget is None or item[1][0] <= budget]
        check(eligible, "Budget cannot pay for the required paths")
        _, (_, _, indices) = min(eligible, key=priority)
        rows = self.required + tuple(self.options[i][0] for i in indices)
        report = describe(self.matrix, rows, self.reset_cost)
        complete = not report["missed"] and (self.goal == "detect" or not report["unresolved"])
        return {
            "goal": self.goal,
            "level": self.matrix.level,
            "budget": budget,
            "reset_cost": self.reset_cost,
            "complete": complete,
            **report,
        }


def search(matrix, goal="diagnose", budget=None, reset_cost=0, *, max_states=STATES, max_work=WORK):
    """Exact 0/1 union DP. Refuse oversized runs instead of returning an unproven optimum."""
    check(goal in ("detect", "diagnose"), "Unknown objective")
    check(budget is None or type(budget) is int and budget >= 0, "Invalid budget")
    check(type(reset_cost) is int and reset_cost >= 0, "Invalid reset cost")
    check(type(max_states) is int and max_states > 0, "Invalid state limit")
    check(type(max_work) is int and max_work > 0, "Invalid work limit")
    n = len(matrix.faults)
    required = tuple(r for r in matrix.rows if r.required)
    base_cost = sum(len(r.steps) + reset_cost for r in required)
    check(budget is None or base_cost <= budget, "Budget cannot pay for the required paths")
    base_mask = 0
    for row in required:
        base_mask |= obligations(row.verdicts, n, goal)
    # Equal new obligations have identical effects on every future union.
    cheapest = {}
    for row in matrix.rows:
        if row.required or (budget is not None and base_cost + len(row.steps) + reset_cost > budget):
            continue
        extra = obligations(row.verdicts, n, goal) & ~base_mask
        if extra and (extra not in cheapest or row.key < cheapest[extra].key):
            cheapest[extra] = row
    options = tuple(sorted(((r, m) for m, r in cheapest.items()), key=lambda x: x[0].key))
    states = {base_mask: (base_cost, 0, ())}
    work = 0
    for i, (row, extra) in enumerate(options):
        work += len(states)
        check(work <= max_work, "Work limit exceeded, no optimality claim")
        for mask, (cost, count, indices) in tuple(states.items()):
            union = mask | extra
            price = cost + len(row.steps) + reset_cost
            if union == mask or (budget is not None and price > budget):
                continue
            candidate = price, count + 1, indices + (i,)
            if union not in states or candidate < states[union]:
                states[union] = candidate
                check(len(states) <= max_states, "State limit exceeded, no optimality claim")
    return Search(matrix, goal, reset_cost, budget, required, options, states, work)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("matrix", type=Path)
    parser.add_argument("--goal", choices=("detect", "diagnose"), default="diagnose")
    parser.add_argument("--budget", type=int, help="inclusive cost cap, including required rows")
    parser.add_argument(
        "--reset-cost", type=int, default=0, help="extra cost per session, including the first"
    )
    parser.add_argument("--max-states", type=int, default=STATES)
    parser.add_argument("--max-work", type=int, default=WORK, help="maximum DP state transitions visited")
    parser.add_argument("--require-all", action="store_true", help="exit 1 for a partial optimum")
    args = parser.parse_args(argv)
    try:
        table = Matrix.parse(load(args.matrix))
        solved = search(
            table,
            args.goal,
            args.budget,
            args.reset_cost,
            max_states=args.max_states,
            max_work=args.max_work,
        )
        result = solved.best()
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(str(exc))
    result["search"] = {
        "measured_rows": len(table.rows),
        "optional_profiles": len(solved.options),
        "states": len(solved.states),
        "transitions": solved.transitions,
    }
    print(json.dumps(result, indent=2))
    return int(args.require_all and not result["complete"])


if __name__ == "__main__":
    raise SystemExit(main())

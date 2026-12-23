"""Look for indistinguishable missing equality predicates in a synthetic fixture.

All comparisons use type-strict JSON equality. This is a test of the fixture,
not of a database, its collation, a handler or an authorization decision.
"""

from __future__ import annotations

from collections import Counter

from .spec import Obj, canonical, keys, require, valid_id

KEYS = "rowprobekit/keys-v1"
MAX_MATCH = 10


def _fields(value: object, maximum: int) -> list[str]:
    require(
        type(value) is list and 1 <= len(value) <= maximum and all(valid_id(f) for f in value),
        "Use a nonempty list of public column aliases within the field limit",
    )
    require(len(set(value)) == len(value), "Duplicate column")
    return value


def _subset(value: object, names: list[str]) -> list[str]:
    fields = _fields(value, MAX_MATCH)
    require(set(fields) <= set(names), "Expected a subset of the match columns")
    return fields


def audit_keys(
    records: Obj,
    *,
    target: str,
    match: list[str],
    unique: list[list[str]] | None = None,
    project: list[str] | None = None,
    omit: list[str] | None = None,
) -> Obj:
    """Analyze one successful single-row query over ordered synthetic records.

    match lists 1–10 equality predicates. unique contains asserted unique
    subsets, defaulting to the full key. project optionally names fields
    whose values could make a wrong match appear indistinguishable. To
    inspect a particular dropped subset, also supply omit.

    A second row is eligible after dropping D iff its set of differing fields
    is contained in D. Every minimal feasible D must intersect every declared
    unique key and needs a row differing on exactly D. Show these smallest
    useful additions without inventing business values or violating keys.
    """
    canonical(records)
    require(
        type(records) is dict and 1 <= len(records) <= 4096 and valid_id(target) and target in records,
        "Use 1–4096 synthetic records and an existing target alias",
    )
    names = _fields(match, MAX_MATCH)
    columns = _fields(project, 32) if project is not None else []
    constraints = [names] if unique is None else unique
    require(type(constraints) is list and 1 <= len(constraints) <= 16, "Use 1–16 unique keys")
    slots = {key: 1 << i for i, key in enumerate(names)}

    def mask(fields: list[str]) -> int:
        return sum(slots[f] for f in _subset(fields, names))

    def labels(bits: int) -> list[str]:
        return [f for f in names if bits & slots[f]]

    declared = [mask(group) for group in constraints]
    require(len(set(declared)) == len(declared), "Repeated unique key")
    focus = mask(omit) if omit is not None else None
    # Equality classes keep an unusually long target value from being copied
    # once per row or indexed once per declared key.
    values: dict[bytes, int] = {}
    lookup = {}
    displayed = {}
    for row, record in records.items():
        require(
            valid_id(row) and type(record) is dict and all(f in record for f in (*names, *columns)),
            "Each record needs a public alias and the selected columns",
        )
        encoded = {}
        for key in names:
            value = record[key]
            require(type(value) in (bool, int, str), "Match columns require non-null scalar values")
            token = canonical(value)
            encoded[key] = values.setdefault(token, len(values))
        lookup[row] = encoded
        if columns:
            displayed[row] = tuple(canonical(record[f]) for f in columns)
    for group in constraints:
        keys_in_use = {tuple(row[c] for c in group) for row in lookup.values()}
        require(len(keys_in_use) == len(lookup), "The fixture violates a declared unique key")

    # Count only the competitors, never the requested row. The original
    # position matters for tools which take the first or last eligible row.
    seen = Counter()
    earlier = Counter()
    equal = Counter()
    passed = False
    for row, projection in lookup.items():
        if row == target:
            passed = True
            continue
        bits = sum(slots[f] for f in names if projection[f] != lookup[target][f])
        seen[bits] += 1
        if not passed:
            earlier[bits] += 1
        if columns and displayed[row] == displayed[target]:
            equal[bits] += 1

    limit = 1 << len(names)
    # Subset sums. For each D include every competitor differing only within D.
    totals = [[table[d] for d in range(limit)] for table in (seen, earlier, equal)]
    for bit in slots.values():
        for d in range(1, limit):
            if bit & d:
                for table in totals:
                    table[d] += table[d ^ bit]

    def possible(d: int) -> bool:
        return all(d & key for key in declared)

    def describe(d: int) -> Obj:
        competitors, before, same = (table[d] for table in totals)
        return {
            "omit": labels(d),
            "status": "witness" if competitors else "gap" if possible(d) else "unique",
            "before": before,
            "after": competitors - before,
            **({"same_projection": same} if columns else {}),
        }

    groups = []
    counts = {"witness": 0, "gap": 0, "unique": 0}
    for d in range(1, limit):
        row = describe(d)
        counts[row["status"]] += 1
        if possible(d) and not any(possible(d ^ bit) for bit in slots.values() if bit & d):
            groups.append(row)
    return {
        "format": "rowprobekit/key-audit-v1",
        "verdict": "review" if counts["gap"] else "pass",
        "target": target,
        "records": len(records),
        "match": list(names),
        "unique": [labels(bits) for bits in declared],
        "project": list(columns),
        "counts": counts,
        "minimum": groups,
        "unique_when_dropped": [k for k in names if not possible(slots[k])],
        **({"focus": describe(focus)} if focus is not None else {}),
    }


def key_document(plan: Obj, *, omit: list[str] | None = None) -> Obj:
    """Use the saved omission unless overridden. An empty saved list keeps all filters."""
    canonical(plan)
    keys(plan, {"format", "target", "records", "match"}, {"unique", "project", "omit"})
    require(plan["format"] == KEYS, "Expected rowprobekit/keys-v1")
    for name in ("unique", "project", "omit"):
        require(name not in plan or type(plan[name]) is list, "Optional key lists cannot be null")
    saved = plan.get("omit") or None
    if saved is not None and omit is not None:
        # audit_keys validates the effective selection. Check the overridden one too.
        _subset(saved, _fields(plan["match"], MAX_MATCH))
    return audit_keys(
        plan["records"],
        target=plan["target"],
        match=plan["match"],
        unique=plan.get("unique"),
        project=plan.get("project"),
        omit=saved if omit is None else omit,
    )


def key_summary(report: Obj) -> str:
    count = report["counts"]
    lines = [
        f"{report['verdict'].upper()}  fixture only  {report['target']}  {report['records']} records",
        f"  {count['witness']} omissions expose competitors, {count['gap']} untested, "
        f"{count['unique']} retain a unique key",
    ]
    if report["unique_when_dropped"]:
        lines.append(
            "  test denied or absent targets separately: " + ", ".join(report["unique_when_dropped"])
        )
    for name, items in (
        ("minimal", report["minimum"]),
        ("focus", [report["focus"]] if "focus" in report else []),
    ):
        for item in items:
            line = f"  {name}  -{'/'.join(item['omit'])}  {item['status']}"
            if item["status"] == "witness":
                line += f"  before={item['before']} after={item['after']}"
                if "same_projection" in item:
                    line += f" same_projection={item['same_projection']}"
            lines.append(line)
    return "\n".join(lines)

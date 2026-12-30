"""Require one independently approved snapshot to explain a complete allocation batch."""

from __future__ import annotations

from .allocations import check_allocations
from .spec import MAX_FETCHES, Obj, canonical, keys, require, valid_id


def _fields(facts: Obj) -> None:
    require(
        type(facts) is dict
        and 1 <= len(facts) <= 32
        and all(valid_id(k) and type(v) in (str, int, bool) for k, v in facts.items()),
        "Expected 1 to 32 named string, integer or boolean facts",
    )


def _observations(outputs: list[Obj]):
    """Separate monetary evidence without weakening check_allocations' strict schema."""
    plain, observed = [], []
    remaining = MAX_FETCHES
    for i, row in enumerate(outputs):
        keys(row, {"target", "amount", "parts"})
        parts = row["parts"]
        if parts is None:
            plain.append(row)
            observed.append(([i, None], None, None))
            continue
        require(type(parts) is list and len(parts) <= remaining, "Expected bounded contribution lists")
        remaining -= len(parts)
        amounts = []
        for j, part in enumerate(parts):
            keys(part, {"source", "amount", "facts"})
            source, facts = part["source"], part["facts"]
            if facts is not None:
                _fields(facts)
                require(source is not None, "An unknown source requires unknown facts")
            observed.append(([i, j], source, facts))
            amounts.append({"source": source, "amount": part["amount"]})
        plain.append({**row, "parts": amounts})
    return plain, observed


def _conflict(observed, approved):
    for position, source, fields in observed:
        # An unapproved source is already a monetary contract violation.
        if fields is None or source not in approved:
            continue
        reference = approved[source]
        if any(
            type(value) is not type(reference[k]) or value != reference[k] for k, value in fields.items()
        ):
            return position
    return None


def check_allocation_snapshots(
    *, snapshots: list[Obj], outputs: list[Obj], require_unique: bool = False
) -> Obj:
    """Check an export against complete alternatives, never a union of allowed rows.

    Each snapshot has active (a policy Boolean), expected (approved cells
    for check_allocations) and facts (a nonempty field map per source).
    Keep the projected field names fixed for a source across all editions.
    Add facts to every output part at the final writer. Supply a subset for
    partial evidence, None for absent facts, and None for unobserved parts
    as in check_allocations. Input data must be bounded, strict JSON.

    compatible lists positions of editions with no proven contradiction.
    eligible is the active subset. Gaps require review if any eligible
    edition survives. With require_unique, even complete observations must
    distinguish a single listed edition, including inactive alternatives.
    A content match cannot prove which transaction supplied a value.

    Positions are zero-based. A conflict identifies the first contradictory
    [output, part] per edition. Gaps use null as the part of an unobserved
    row. No field values, source aliases or amounts appear in the result.
    """
    require(
        type(snapshots) is list
        and 1 <= len(snapshots) <= 16
        and type(outputs) is list
        and len(outputs) <= MAX_FETCHES
        and type(require_unique) is bool,
        "Expected 1 to 16 snapshots, bounded output rows and a Boolean uniqueness option",
    )
    canonical(snapshots)
    canonical(outputs)
    amounts, observed = _observations(outputs)
    schemas, checks = {}, []
    for snapshot in snapshots:
        keys(snapshot, {"active", "expected", "facts"})
        facts = snapshot["facts"]
        require(type(snapshot["active"]) is bool and type(facts) is dict, "Invalid snapshot policy")
        check = check_allocations(expected=snapshot["expected"], outputs=amounts)
        checks.append(check)
        sources = {cell["source"] for cell in snapshot["expected"]}
        require(sources and set(facts) == sources, "Supply exactly the approved sources' facts")
        for source, fields in facts.items():
            _fields(fields)
            names = set(fields)
            require(schemas.setdefault(source, names) == names, "Inconsistent source projection")

    gaps = []
    for position, source, fields in observed:
        if fields is None:
            gaps.append(position)
        elif source in schemas:
            require(fields.keys() <= schemas[source], "Unexpected observed fact name")
            if fields.keys() != schemas[source]:
                gaps.append(position)

    candidates, compatible, eligible = [], [], []
    for index, (item, check) in enumerate(zip(snapshots, checks, strict=True)):
        conflict = _conflict(observed, item["facts"])
        differences = check["pairs"]
        candidates.append(
            {
                "allocation": check["verdict"],
                "codes": check["codes"],
                "cell": differences.index("different") if "different" in differences else None,
                "conflict": conflict,
            }
        )
        if check["verdict"] != "fail" and conflict is None:
            compatible.append(index)
            if item["active"]:
                eligible.append(index)

    if not compatible:
        monetary = all(check["verdict"] == "fail" for check in checks)
        verdict, reason = "fail", "ALLOCATION_CONFLICT" if monetary else "NO_COMMON_SNAPSHOT"
    elif not eligible:
        verdict, reason = "fail", "NO_ACTIVE_MATCH"
    elif gaps:
        verdict, reason = "review", "UNKNOWN_EVIDENCE"
    elif require_unique and len(compatible) != 1:
        verdict, reason = "review", "AMBIGUOUS_EDITION"
    else:
        verdict, reason = "pass", "SUPPORTED"
    return {
        "format": "rowprobekit/allocation-snapshots-v1",
        "verdict": verdict,
        "reason": reason,
        "compatible": compatible,
        "eligible": eligible,
        "gaps": gaps,
        "candidates": candidates,
    }

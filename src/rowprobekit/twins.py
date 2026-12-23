"""Paired black-box checks for lookups over controlled, in-memory records."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from .engine import compare
from .record import capture, ok
from .spec import SPEC, Obj, bind_fixture, canonical, freeze, require, valid_id

Lookup = Callable[[Obj, str], Obj]
_MISSING = object()


def check_pair(
    reference: Lookup,
    candidate: Lookup,
    *,
    records: Obj,
    target: str,
    neighbor: str,
    field: str,
    alternate: Any,
    expected: Obj,
    changed: Obj,
    name: str = "lookup",
) -> Obj:
    """Test a single same-value distractor, preserving the given record order.

    Each callable takes (fresh_records, target_key) and returns a projected
    object. Use capture() if independently observed rows or denials matter.
    """
    require(valid_id(neighbor) and neighbor != target, "Expected two distinct fixture identifiers")
    return _check(
        reference,
        candidate,
        records,
        target,
        field,
        alternate,
        expected,
        changed,
        name,
        neighbor=neighbor,
        rotate=False,
    )


def check_records(
    reference: Lookup,
    candidate: Lookup,
    *,
    records: Obj,
    target: str,
    field: str,
    alternate: Any = _MISSING,
    alternates: Obj | None = None,
    expected: Obj,
    changed: Obj,
    name: str = "lookup",
    rotate: bool = True,
) -> Obj:
    """For an order-independent lookup, edit each other record in isolation.

    By default every record gets one turn in the last position, using cyclic
    rotations, not a factorial search. Only use when every non-target edit
    must keep the result identical. Give one alternate for every row or an
    alternates mapping keyed by every record ID. Values must actually change.
    """
    require(
        type(records) is dict and 2 <= len(records) <= 31, "Expected between 2 and 31 synthetic records"
    )
    require(type(rotate) is bool, "The rotate option must be boolean")
    require(
        (alternate is _MISSING) == (alternates is not None),
        "Provide either alternate or a complete alternates mapping",
    )
    if alternates is not None:
        require(
            type(alternates) is dict and set(alternates) == set(records),
            "The alternates mapping must cover exactly the fixture records",
        )
    return _check(
        reference,
        candidate,
        records,
        target,
        field,
        alternate,
        expected,
        changed,
        name,
        neighbor=None,
        rotate=rotate,
        alternates=alternates,
    )


def _check(
    reference: Lookup,
    candidate: Lookup,
    records: Obj,
    target: str,
    field: str,
    alternate: Any,
    expected: Obj,
    changed: Obj,
    name: str,
    *,
    neighbor: str | None,
    rotate: bool,
    alternates: Obj | None = None,
) -> Obj:
    require(callable(reference) and callable(candidate), "Expected two lookup functions")
    require(
        type(records) is dict and valid_id(target) and target in records,
        "Expected a synthetic target identifier",
    )
    require(type(field) is str and bool(field), "Expected a field name")
    raw = freeze(records)
    keys = list(records)
    if neighbor is None:
        edits = {f"other-{i:02d}": k for i, k in enumerate(keys, 1) if k != target}
    else:
        edits = {"neighbor": neighbor}
    changes = {
        key: (alternate if alternates is None else alternates[key]) for key in (target, *edits.values())
    }
    freeze(changes)
    replacement = {key: freeze(value) for key, value in changes.items()}
    for key in changes:
        alternative = canonical(changes[key])
        require(
            valid_id(key) and type(records.get(key)) is dict and field in records[key],
            "Missing fixture record or field",
        )
        initial = canonical(records[key][field])
        if neighbor is not None and key == neighbor:
            require(initial == canonical(records[target][field]), "Paired values must start equal")
        require(initial != alternative, "The alternate must change the chosen field in each edited record")

    cases, shifts = [], {}
    probes = [{"id": k, "kind": "invariant"} for k in edits]
    probes.append({"id": "target", "kind": "responsive", "expect": changed})
    for shift in range(len(keys) if rotate else 1):
        label = "paired" if neighbor is not None else f"order-{shift + 1:02d}"
        shifts[label] = shift
        cases.append(
            {"id": label, "tool": name, "args": {"key": target}, "expect": expected, "probes": probes}
        )
    contract = bind_fixture(
        {
            "format": SPEC,
            "name": "paired-lookup" if neighbor is not None else "record-lookup",
            "cases": cases,
        },
        {
            "plan": "rotation-v1",
            "records": records,
            "field": field,
            "edits": edits,
            "changes": changes,
            "shifts": shifts,
        },
    )

    def run(build: str, fn: Lookup) -> Obj:
        def invoke(case, probe, _name, args):
            shift = shifts[case]
            source = json.loads(raw)
            snapshot = {k: source[k] for k in keys[shift:] + keys[:shift]}
            if probe != "base":
                key = target if probe == "target" else edits[probe]
                snapshot[key][field] = json.loads(replacement[key])
            return ok(fn(snapshot, args["key"]))

        return capture(contract, build, invoke)

    return compare(contract, run("reference", reference), run("candidate", candidate))

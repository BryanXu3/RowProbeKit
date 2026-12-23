"""Check read-only entitlement previews over isolated, synthetic grant records.

The profile is an exact tuple match. A positive decision needs a single
active grant with all dimensions. A missing grant is an allowed negative
answer, while an ineligible reviewer must receive an explicit denial.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from itertools import combinations, permutations

from .engine import compare
from .record import capture, denied, ok
from .spec import SPEC, Obj, bind_fixture, canonical, keys, require, valid_id

DIMENSIONS = ("subject", "app", "feature", "field", "action", "region")
Preview = Callable[[Obj, Obj, bool], Obj | None]


def _literal_changes(request: Obj) -> Iterator[tuple[str, Obj]]:
    """Use only when the domain accepts arbitrary case-sensitive text codes."""
    for key, value in request.items():
        if value.swapcase() != value:
            yield f"case-{key}", {key: value.swapcase()}
    for first, second in permutations(DIMENSIONS, 2):
        a, b = request[first], request[second]
        # Retain a+b while moving the boundary. Both codes must stay non-empty.
        if len(b) > 1:
            yield f"boundary-{first}-{second}", {first: a + b[0], second: b[1:]}
        elif len(a) > 1:
            yield f"boundary-{first}-{second}", {first: a[:-1], second: a[-1] + b}


def _profile(request: Obj, alternates: Obj, literal_edits: bool, name: str):
    """Generate expectations from the policy, independently of either callable."""
    full = {**request, "active": True, "role": "role-a"}
    off = {**full, "active": False}
    side = {**full, "role": "role-b"}
    contexts = {}
    cases = []

    def start(label, rows, covered=True):
        case = {
            "id": label,
            "tool": name,
            "args": request,
            "expect": {"covered": covered},
            "probes": [],
        }
        cases.append(case)
        contexts[label] = {"base": rows}

        def add(probe, edited, flips=False):
            item = {"id": probe, "kind": "responsive" if flips else "invariant"}
            if flips:
                item["expect"] = {"covered": not covered}
            case["probes"].append(item)
            contexts[label][probe] = edited

        def revoke():
            case["probes"].append({"id": "withdrawn", "kind": "deny"})
            contexts[label]["withdrawn"] = rows

        return add, revoke

    add, revoke = start("one-grant", {"A": full})
    add("rename-role", {"A": side})
    for dim in DIMENSIONS:
        add(f"edit-{dim}", {"A": {**full, dim: alternates[dim]}}, flips=True)
    add("inactive", {"A": off}, flips=True)
    revoke()

    add, revoke = start("no-grant", {}, covered=False)
    add("inactive", {"A": off})
    add("activate", {"A": full}, flips=True)
    revoke()

    # A second grant can be equivalent, or be almost correct. The complete
    # one must remain effective whichever record is inserted first.
    add, revoke = start("duplicates", {"A": full, "B": full})
    add("disable-first", {"A": off, "B": full})
    add("disable-last", {"A": full, "B": off})
    add("disable-both", {"A": off, "B": off}, flips=True)
    near = {**full, "region": alternates["region"]}
    add("first-near", {"A": near, "B": full})
    add("last-near", {"B": full, "A": near})
    revoke()

    # The union covers all requested values but neither grant covers them
    # together. Repeat each split both within a role and across two roles.
    for label, second in (("one-role", full), ("two-roles", side)):
        add, revoke = start(label, {"A": full, "B": second})
        add("unrelated", {"A": full, "B": {**second, **alternates}})
        for x, y in combinations(DIMENSIONS, 2):
            rows = {"A": {**full, x: alternates[x]}, "B": {**second, y: alternates[y]}}
            add(f"split-{x}-{y}", rows, flips=True)
        revoke()

    if literal_edits:
        edits = list(_literal_changes(request))
        if edits:
            add, revoke = start("literal-codes", {"A": full})
            add("different-role", {"A": side})
            for label, fields in edits:
                add(label, {"A": {**full, **fields}}, flips=True)
            revoke()

    spec = bind_fixture(
        {"format": SPEC, "name": "grant-coverage", "cases": cases},
        {"profile": "single-grant-v1", "literal_edits": literal_edits, "contexts": contexts},
    )
    return spec, contexts


def check_grants(
    reference: Preview,
    candidate: Preview,
    *,
    request: Obj,
    alternates: Obj,
    literal_edits: bool = False,
    name: str = "preview",
) -> Obj:
    """Compare two exact-match previews, never a live approval or revocation.

    Both dictionaries need distinct, valid synthetic strings for each of
    subject, app, feature, field, action and region. Every generated row also
    has a role label and an active Boolean. Callbacks get fresh copies of
    (rows, request, reviewer_active), and return the entire response object
    or None for an *explicit* business refusal without data. Do not map errors
    or timeouts to None. Use capture() directly for tri-state observers.

    Use literal_edits only when variations in case and the boundaries between
    text fields are legal inputs whose values must remain distinct. This
    profile does not model inheritance, wildcards, priority or deny overrides.
    """
    require(callable(reference) and callable(candidate), "Expected two preview functions")
    require(type(literal_edits) is bool and valid_id(name), "Invalid preview settings")
    for values in (request, alternates):
        keys(values, set(DIMENSIONS))
        require(
            all(type(v) is str and 0 < len(v) <= 256 for v in values.values()),
            "Use nonempty synthetic text codes up to 256 characters",
        )
        canonical(values)
    require(all(request[k] != alternates[k] for k in DIMENSIONS), "Change every alternate dimension")
    stable = {dim: request[dim] for dim in DIMENSIONS}
    changed = {dim: alternates[dim] for dim in DIMENSIONS}
    spec, contexts = _profile(stable, changed, literal_edits, name)

    def observe(version, fn):
        def handler(case, probe, _tool, args):
            rows = {key: dict(row) for key, row in contexts[case][probe].items()}
            result = fn(rows, args, probe != "withdrawn")
            return denied() if result is None else ok(result)

        return capture(spec, version, handler)

    return compare(spec, observe("reference", reference), observe("candidate", candidate))

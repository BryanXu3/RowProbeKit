"""Enumerate a tiny two-value domain, independently of the probe generator.

This is a post-hoc *direct* comparison, not a RowProbeKit campaign. The
oracle is computed from construction bits rather than parsing grants again.
"""

import argparse
import json
from itertools import product

from examples.grants import ALTERNATES, REQUEST
from rowprobekit import loads

from .replay import ROOT, check
from .versions import VARIANTS


def alphabet():
    dims = ("subject", "app", "feature", "field", "action", "region")
    check(set(REQUEST) == set(ALTERNATES) == set(dims), "Expected the six-dimensional example")
    check(all(REQUEST[k] != ALTERNATES[k] for k in dims), "Need distinct symbols")
    for bits in product((0, 1), repeat=6):
        values = {key: (REQUEST if bit else ALTERNATES)[key] for bit, key in zip(bits, dims, strict=True)}
        for role, active in product(("R1", "R2"), (True, False)):
            yield {**values, "role": role, "active": active}, active and all(bits)


def evaluate():
    options = list(alphabet())
    valid = {"covered": True}
    no = {"covered": False}
    outcomes = {
        key: {"overstated": 0, "understated": 0, "incorrect_denial": 0, "decision_after_revocation": 0}
        for key in VARIANTS
    }
    tables = positives = 0
    for size in (0, 1, 2):
        for pair in product(options, repeat=size):
            tables += 1
            included = any(matches for _, matches in pair)
            positives += int(included)
            rows = {label: row for label, (row, _) in zip("AB", pair, strict=False)}
            expected = valid if included else no
            for key, fn in VARIANTS.items():
                counts = outcomes[key]
                if fn(rows, REQUEST, False) is not None:
                    counts["decision_after_revocation"] += 1
                actual = fn(rows, REQUEST, True)
                if actual is None:
                    counts["incorrect_denial"] += 1
                elif actual != expected:
                    counts["understated" if included else "overstated"] += 1
    return {
        "row_options": len(options),
        "ordered_tables": tables,
        "covered_tables": positives,
        "reviewer_states": 2,
        "inputs_per_version": 2 * tables,
        "disagreements": outcomes,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Compare with the bounded enumeration.")
    args = parser.parse_args()
    results = evaluate()
    if args.check:
        check(results == loads((ROOT / "universe.json").read_bytes()), "Enumeration changed")
        print("Bounded enumeration matches the stored observations.")
    else:
        print(json.dumps(results, indent=2, sort_keys=True))

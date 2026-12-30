"""Check source-by-destination conservation independently of output grouping."""

import json
import unittest
from copy import deepcopy
from itertools import permutations, product

from rowprobekit import InputError, check_allocations


def cell(source, target, amount):
    return {"source": source, "target": target, "amount": amount}


def out(target, amount, *parts):
    return {
        "target": target,
        "amount": amount,
        "parts": [{"source": source, "amount": units} for source, units in parts],
    }


class AllocationTests(unittest.TestCase):
    expected = [cell("A", "X", 60), cell("A", "Y", 40), cell("B", "X", 40), cell("B", "Y", 60)]

    def check(self, *outputs):
        return check_allocations(expected=self.expected, outputs=list(outputs))

    def test_order_split_and_merge(self):
        rows = [
            out("X", 70, ("B", 40), ("A", 30)),
            out("X", 30, ("A", 30)),
            out("Y", 100, ("A", 40), ("B", 60)),
        ]
        for order in permutations(rows):
            self.assertEqual(
                self.check(*order),
                {
                    "format": "rowprobekit/allocations-v1",
                    "verdict": "pass",
                    "codes": [],
                    "pairs": ["match"] * 4,
                    "unexpected": [],
                    "unbalanced": [],
                    "untraced": [],
                },
            )
        self.assertEqual(
            self.check(out("X", 100, ("B", 40), ("A", 10), ("A", 50)), rows[-1])["verdict"], "pass"
        )

    def test_all_margins_and_source_sets_match(self):
        result = self.check(out("X", 100, ("A", 40), ("B", 60)), out("Y", 100, ("A", 60), ("B", 40)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["codes"], ["ALLOCATION_MISMATCH"])
        self.assertEqual(result["pairs"], ["different"] * 4)

    def test_unknown_across_targets_is_never_borrowed(self):
        result = self.check(out("X", 100, (None, 100)), out("Y", 100, ("A", 60), (None, 40)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["codes"], ["ALLOCATION_MISMATCH", "UNKNOWN_SOURCE"])
        self.assertEqual(result["pairs"], ["unknown", "different", "unknown", "different"])
        self.assertEqual(result["untraced"], [0, 1])

    def test_one_solution_is_still_review(self):
        result = self.check(out("X", 100, ("A", 60), (None, 40)), out("Y", 100, ("A", 40), ("B", 60)))
        self.assertEqual(result["verdict"], "review")
        self.assertEqual(result["pairs"], ["match", "match", "unknown", "match"])
        self.assertEqual(result["untraced"], [0])

    def test_absent_observer_and_empty_observed_list_differ(self):
        blind = [{"target": target, "amount": 100, "parts": None} for target in ("X", "Y")]
        self.assertEqual(self.check(*blind)["verdict"], "review")
        self.assertEqual(self.check(*blind)["pairs"], ["unknown"] * 4)
        blind[1]["parts"] = []
        result = self.check(*blind)
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["unbalanced"], [1])

    def test_hidden_sources_do_not_mask_bad_center_totals(self):
        result = self.check(out("X", 101, (None, 101)), out("Y", 99, (None, 99)))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual(result["codes"], ["TARGET_TOTAL", "UNKNOWN_SOURCE"])

    def test_parts_balance_per_output_even_when_aggregate_agrees(self):
        result = self.check(
            out("X", 41, ("B", 40)), out("X", 59, ("A", 60)), out("Y", 100, ("A", 40), ("B", 60))
        )
        self.assertEqual(result["codes"], ["PART_TOTAL"])
        self.assertEqual(result["unbalanced"], [0, 1])

    def test_unapproved_routes_and_empty_contract(self):
        self.assertEqual(check_allocations(expected=[], outputs=[])["verdict"], "pass")
        self.assertEqual(self.check()["codes"], ["ALLOCATION_MISMATCH", "TARGET_TOTAL"])
        result = self.check(out("X", 100, ("C", 10), (None, 90)), out("Z", 100, (None, 100)))
        self.assertEqual(result["unexpected"], [0, 1])
        self.assertIn("UNAPPROVED", result["codes"])
        result = check_allocations(
            expected=[cell("A", "X", 1), cell("B", "Y", 1)],
            outputs=[out("X", 1, ("B", 1)), out("Y", 1, ("A", 1))],
        )
        self.assertEqual(result["unexpected"], [0, 1])

    def test_cross_check_tiny_complete_tables_and_every_erasure(self):
        # Enumerate all completions, treating each hidden unit as divisible.
        # A feasible but unobserved allocation can never pass.
        approved = [cell("A", "X", 1), cell("B", "X", 2), cell("A", "Y", 2), cell("B", "Y", 1)]
        for units in product(("A", "B", None), repeat=6):
            rows = [
                out(target, 3, *[(src, 1) for src in sources])
                for target, sources in zip(("X", "Y"), (units[:3], units[3:]), strict=True)
            ]
            solutions = []
            for completion in product(("A", "B"), repeat=units.count(None)):
                missing = iter(completion)
                full = [src or next(missing) for src in units]
                if full[:3].count("A") == 1 and full[3:].count("A") == 2:
                    solutions.append(full)
            expected = "fail" if not solutions else "review" if None in units else "pass"
            self.assertEqual(check_allocations(expected=approved, outputs=rows)["verdict"], expected, units)

    def test_strict_positive_integer_unit(self):
        for units in (True, False, 0, -1, 1.0, "1", None, 2**53):
            for expected, outputs in (
                ([cell("A", "X", units)], []),
                ([], [out("X", units)]),
                ([], [out("X", 1, ("A", units))]),
            ):
                with self.assertRaises(InputError):
                    check_allocations(expected=expected, outputs=outputs)
        amount = 2**53 - 1
        result = check_allocations(
            expected=[cell("A", "X", amount)], outputs=[out("X", amount, ("A", amount))]
        )
        self.assertEqual(result["verdict"], "pass")

    def test_malformed_shapes_and_limits_do_not_leak_input(self):
        secret = "PrivateAlias"
        row = out("X", 1, (secret, 1))
        item = cell(secret, "X", 1)
        for expected, outputs in (
            (None, []),
            ([], ()),
            ([], [None]),
            ([item, item], []),
            ([{}], []),
            ([{**item, "extra": 3}], []),
            ([cell(None, "X", 1)], []),
            ([cell("A", "!", 1)], []),
            ([], [out(None, 1)]),
            ([], [out("X", 1, (False, 1))]),
            ([], [{**row, "parts": ()}]),
            ([], [{**row, "parts": [{"amount": 1}]}]),
            ([], [{**row, "parts": [None]}]),
            ([], [row] * 65537),
            ([item] * 65537, []),
            ([], [{**row, "parts": row["parts"] * 65536}, row]),
        ):
            with self.assertRaises(InputError) as ctx:
                check_allocations(expected=expected, outputs=outputs)
            self.assertNotIn(secret, str(ctx.exception))
        original = deepcopy(row)
        result = self.check(row)
        self.assertEqual(row, original)
        self.assertNotIn(secret, json.dumps(result))


if __name__ == "__main__":
    unittest.main()

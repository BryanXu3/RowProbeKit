"""Black-box checks for explicit grant lists and the strict CSV subset."""

from collections import Counter
from itertools import combinations, product
from operator import itemgetter
from pathlib import Path
from unittest import TestCase

from rowprobekit import InputError, canonical
from rowprobekit.scope import DIMENSIONS, diff_grants, normalize_grants, parse_grants

HEADER = "role,system,feature,field,action,region"
FIELDS = HEADER.split(",")
LINE = "support,portal,contact,phoneTail,confirm,East"
FIRST = dict(zip(FIELDS, LINE.split(","), strict=True))
OTHER = dict(zip(FIELDS, ["auditor", "desk", "billing", "email", "read", "West"], strict=True))
EXAMPLES = Path(__file__).resolve().parents[1] / "examples" / "scope"


def oracle(approved, candidate):
    """Use direct dictionary comparisons and nested scans, independent of tuple indexing."""
    order = itemgetter(*FIELDS)
    added = sorted((r for r in candidate if r not in approved), key=order)
    removed = sorted((r for r in approved if r not in candidate), key=order)
    retained = sum(r in candidate for r in approved)
    verdict = "review"
    if added:
        verdict = "fail"
    elif retained == len(approved) and retained > 0:
        verdict = "pass"
    return {
        "format": "rowprobekit/access-diff-v1",
        "approved": len(approved),
        "candidate": len(candidate),
        "retained": retained,
        "added": added,
        "removed": removed,
        "recombined": [r for r in added if all(any(old[k] == r[k] for old in approved) for k in FIELDS)],
        "verdict": verdict,
    }


class ScopeTests(TestCase):
    def test_every_pair_of_subsets_including_empty_and_partial_overlaps(self):
        universe = [
            FIRST,
            OTHER,
            dict(FIRST, action="read"),
            dict(OTHER, action="confirm"),
            dict(OTHER, role="ops"),
        ]
        subsets = [list(group) for n in range(len(universe) + 1) for group in combinations(universe, n)]
        for approved, candidate in product(subsets, repeat=2):
            actual = diff_grants(approved, candidate[::-1])
            self.assertEqual(canonical(actual), canonical(oracle(approved, candidate)))

    def test_every_combination_of_two_values_per_dimension(self):
        rows = [
            dict(zip(FIELDS, values, strict=True))
            for values in product(*zip(FIRST.values(), OTHER.values(), strict=True))
        ]
        approved = [FIRST, OTHER]
        result = diff_grants(approved, rows)
        self.assertEqual(result, oracle(approved, rows))
        self.assertEqual(len(result["recombined"]), 62)
        # A known value in the wrong column cannot explain an addition.
        for k, other in zip(FIELDS, FIELDS[1:] + FIELDS[:1], strict=True):
            row = {**FIRST, k: OTHER[other]}
            self.assertEqual(diff_grants(approved, [row])["recombined"], [])

    def test_example_swaps_actions_without_changing_any_column_counts(self):
        approved = parse_grants((EXAMPLES / "approved.csv").read_bytes())
        candidate = parse_grants((EXAMPLES / "candidate.csv").read_bytes())
        for k in FIELDS:
            self.assertEqual(Counter(r[k] for r in approved), Counter(r[k] for r in candidate))
        result = diff_grants(approved, candidate)
        self.assertEqual(result, oracle(approved, candidate))
        self.assertEqual(result["verdict"], "fail")
        self.assertEqual((result["approved"], result["candidate"], result["retained"]), (4, 4, 2))
        self.assertEqual(result["added"], result["recombined"])
        self.assertEqual(
            result["added"], [dict(FIRST, role="auditor", region="West"), dict(FIRST, action="read")]
        )

    def test_tuple_order_boundaries_and_copy_isolation(self):
        self.assertEqual(DIMENSIONS, tuple(FIELDS))
        roles = ["A", "A-", "A0", "AZ", "A_", "Aa", "a"]
        rows = [dict(FIRST, role=r) for r in reversed(roles)]
        result = normalize_grants(rows)
        self.assertEqual([r["role"] for r in result], roles)
        result[0].clear()
        self.assertEqual(rows[-1], dict(FIRST, role="A"))
        self.assertEqual(normalize_grants([]), [])
        left, right = dict(FIRST, role="a", system="bc"), dict(FIRST, role="ab", system="c")
        self.assertEqual(diff_grants([left], [right])["added"], [right])
        self.assertEqual(diff_grants([FIRST], [dict(FIRST, region="east")])["verdict"], "fail")
        candidate = [dict(FIRST, action="read")]
        approved = [FIRST.copy(), OTHER.copy()]
        report = diff_grants(approved, candidate)
        report["removed"][0].clear()
        report["added"][0].clear()
        self.assertEqual(report["recombined"], candidate)
        self.assertEqual(candidate, [dict(FIRST, action="read")])
        self.assertEqual(approved, [FIRST, OTHER])

    def test_invalid_python_inputs_on_either_side(self):
        invalid = [
            None,
            {},
            (FIRST,),
            [None],
            [list(FIRST.values())],
            [dict(FIRST, private="SecretValue")],
            [{k: v for k, v in FIRST.items() if k != "field"}],
            [FIRST, dict(reversed(FIRST.items()))],
            *([dict(FIRST, action=value)] for value in (None, 0, False, b"read", [], {}, "SecretValue!")),
        ]
        for rows in invalid:
            for fn, args in (
                (normalize_grants, [rows]),
                (diff_grants, [rows, []]),
                (diff_grants, [[], rows]),
            ):
                with self.assertRaises(InputError) as caught:
                    fn(*args)
                self.assertNotIn("SecretValue", str(caught.exception))

    def test_maximum_rows_and_aliases(self):
        rows = [dict.fromkeys(FIELDS, f"R{i:047}") for i in range(4096)]
        data = HEADER + "\n" + "".join(",".join(f'"{v}"' for v in r.values()) + "\r\n" for r in rows)
        self.assertEqual(parse_grants(data), rows)
        swapped = [dict(row, action=rows[i - 1]["action"]) for i, row in enumerate(rows)]
        result = diff_grants(rows, swapped)
        for key in ("added", "removed", "recombined"):
            self.assertEqual(len(result[key]), 4096)
        with self.assertRaises(InputError):
            parse_grants(data + LINE)
        with self.assertRaises(InputError):
            normalize_grants([*rows, FIRST])
        for data in (b"x" * 2097153, "x" * 2097153, "é" * 1048577):
            with self.assertRaisesRegex(InputError, "2 MiB"):
                parse_grants(data)

    def test_csv_bom_header_order_quotes_and_record_endings(self):
        for ending, final, bom in product(("\n", "\r\n"), ("", "\n", "\r\n"), ("", "\ufeff")):
            self.assertEqual(parse_grants(bom + HEADER + final), [])
            data = bom + 'region,"action",field,feature,system,role' + ending
            data += 'East,"confirm",phoneTail,contact,"portal",support' + final
            for source in (data, data.encode()):
                grants = parse_grants(source)
                self.assertEqual(grants, [FIRST])
                self.assertEqual(list(grants[0]), FIELDS)

    def test_csv_malformed_input_and_error_redaction(self):
        invalid = [
            None,
            1,
            bytearray(HEADER.encode()),
            b"SecretValue\xff",
            "SecretValue\ud800",
            "",
            "\ufeff",
            "\ufeff\ufeff" + HEADER,
            "\n" + HEADER,
            HEADER + ",",
            HEADER + "\n\n",
            HEADER + "\r",
            HEADER + "\r" + LINE,
            HEADER.replace("role", "region"),
            HEADER.replace("role", "Role"),
            HEADER.replace("role", '"role'),
            HEADER + "\n" + LINE + "\n\n",
            HEADER + "\n" + LINE + "\n" + LINE.replace("East", '"East"'),
        ]
        invalid.extend(
            HEADER + "\n" + line
            for line in (
                LINE + ",",
                LINE + ",SecretValue",
                LINE.rsplit(",", 1)[0],
                LINE + "\r",
                LINE + "\n\n" + LINE,
                LINE.replace("East", '"Ea\nst"'),
                LINE.replace("East", '"Ea,st"'),
            )
        )
        invalid.extend(
            HEADER + "\n" + LINE.replace("East", value)
            for value in (
                "",
                '""',
                " ",
                " East",
                "East ",
                "E\tast",
                "East\x00",
                "East\v",
                "E\u2028ast",
                "東",
                "a" * 49,
                "_a",
                "2x",
                "*",
                "E*",
                "?",
                "E.st",
                "+123",
                "-123",
                "@read",
                "=SecretValue",
                '"=SecretValue"',
                '"East',
                'East"',
                'Ea"st',
                '""East""',
                '"E""ast"',
                ' "East"',
                '"East" ',
                '"East"x',
            )
        )
        for source in invalid:
            with self.subTest(source=source), self.assertRaises(InputError) as caught:
                parse_grants(source)
            self.assertNotIn("SecretValue", str(caught.exception))

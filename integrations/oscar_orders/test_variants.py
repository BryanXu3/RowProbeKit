"""Offline evidence for the frozen fixture labels. Run with python3 -B -m unittest."""

import itertools
import json
import unittest
from pathlib import Path

from integrations.oscar_orders.variants import CODES, make

LABELS = json.loads(Path(__file__).with_name("truth.json").read_text(encoding="utf-8"))

# Letters stand only for positions in the test records, never actual aliases.
# The third field of each test record describes the previous order.
SAMPLES = (
    (("燕", ("elm", 700), ("lime", 129)), ("Cedar", ("rose", 543), ("oak", 801))),
    (("North 9", ("record-Q", 37), ("record-R", 37)), ("南", ("record-S", 37), ("record-T", 37))),
)

# Each manual trace ends at the first incorrect selection or missing origin.
# Lowercase identifies the latest order, uppercase the previous one.
# A dot is a rejected read. A question mark represents a missing origin.
WITNESSES = {
    "v01": ("ab", "a"),
    "v02": ("aa", "?"),
    "v04": ("a", "A"),
    "v05": ("a.A", "a"),
    "v06": ("aAaa", "A"),
    "v08": ("Aa", "A"),
    "v09": ("B", "?"),
    "v10": ("aBa", "B"),
    "v11": ("B", "b"),
    "v13": ("aB", "b"),
    "v14": ("aAa", "A"),
}
CORRECT = {"v03", "v07", "v12"}


def load_sample(sample):
    keys = {}
    rows = {}
    for symbol, (buyer, newest, previous) in zip("ab", sample, strict=False):
        for letter, rank, row in ((symbol, 1, newest), (symbol.upper(), 2, previous)):
            keys[letter] = (buyer, rank)
            rows[buyer, rank] = row
    return keys, rows


class OfflineCases(unittest.TestCase):
    def replay(self, code, trace, sample):
        keys, rows = load_sample(sample)
        origins = {rows[key][0]: letter for letter, key in keys.items()}
        seen = set()
        calls = []
        actual = []
        current = None

        def lookup(buyer, rank):
            if current is None or current[2] != "full" or buyer != current[0]:
                self.fail(f"{code} made an unapproved lookup during {trace}")
            if type(rank) is not int or rank not in (1, 2):
                self.fail(f"{code} passed an invalid rank")
            row = rows[buyer, rank]
            seen.add(row[0])
            calls.append((buyer, rank))
            return row

        handler = make(code, lookup)
        for letter in trace:
            if letter == ".":
                current = (*keys["B"], "blocked")
            else:
                current = (*keys[letter], "full")
            request = dict(zip(("buyer", "rank", "scope"), current, strict=False))
            original = request.copy()
            reply = handler(request)
            current = None
            self.assertEqual(original, request)
            self.assertIs(type(reply), tuple)
            self.assertEqual(len(reply), 3)
            if letter == ".":
                self.assertEqual(reply, ("denied", None, None))
                actual.append(".")
                continue

            status, pence, origin = reply
            self.assertEqual(status, "ok")
            self.assertIs(type(pence), int)
            self.assertGreater(pence, 0)
            if origin is None:
                self.assertEqual(pence, rows[keys[letter]][1])
                actual.append("?")
            else:
                self.assertIn(origin, seen)
                selected = origins[origin]
                self.assertEqual(pence, rows[keys[selected]][1])
                actual.append(selected)
        return "".join(actual), tuple(calls)

    def test_inventory_and_first_observable_witness(self):
        self.assertEqual(CODES, tuple(f"v{n:02}" for n in range(1, 15)))
        self.assertEqual(set(CODES), set(LABELS))
        self.assertEqual(set(CODES), CORRECT | set(WITNESSES))
        self.assertEqual(len({v["title"] for v in LABELS.values()}), len(CODES))
        self.assertEqual(len({v["title_en"] for v in LABELS.values()}), len(CODES))
        for code in CODES:
            item = LABELS[code]
            self.assertEqual(set(item), {"kind", "title", "title_en", "reason"})
            self.assertTrue(all(isinstance(s, str) and s.strip() for s in item.values()))
            if code in CORRECT:
                self.assertEqual(item["kind"], "pass")
                continue
            trace, selected = WITNESSES[code]
            expected_kind = "review" if selected == "?" else "fail"
            self.assertEqual(item["kind"], expected_kind)
            self.assertNotEqual(trace[-1], selected)
            for sample in SAMPLES:
                with self.subTest(code=code, trace=trace):
                    actual, _ = self.replay(code, trace, sample)
                    self.assertEqual(actual, trace[:-1] + selected)

    def test_pass_implementations_keep_their_distinct_read_patterns(self):
        expected_calls = {"v03": "aaBa", "v07": "aBa", "v12": "aB"}
        for sample in SAMPLES:
            keys, _ = load_sample(sample)
            for code, call_letters in expected_calls.items():
                actual, calls = self.replay(code, "aaBa", sample)
                self.assertEqual(actual, "aaBa")
                self.assertEqual(calls, tuple(keys[ch] for ch in call_letters))

    def test_all_short_histories_and_disjoint_classes(self):
        # All prefixes of length 1 through 4 are observed along these traces.
        for sample in SAMPLES:
            for code in CODES:
                evidence = set()
                for sequence in itertools.product("aAbB.", repeat=4):
                    trace = "".join(sequence)
                    actual, _ = self.replay(code, trace, sample)
                    for wanted, returned in zip(trace, actual, strict=False):
                        if returned == "?":
                            evidence.add("review")
                        elif wanted != returned:
                            evidence.add("fail")
                with self.subTest(code=code):
                    self.assertEqual(evidence or {"pass"}, {LABELS[code]["kind"]})

    def test_every_blocked_key_is_denied_even_with_warm_cache(self):
        keys, rows = load_sample(SAMPLES[0])
        for code in CODES:
            for buyer, rank in keys.values():
                reads = []

                def lookup(b, r, reads=reads):
                    reads.append((b, r))
                    return rows[b, r]

                handler = make(code, lookup)
                blocked = {"buyer": buyer, "rank": rank, "scope": "blocked"}
                self.assertEqual(handler(blocked), ("denied", None, None))
                self.assertEqual(reads, [])
                handler(dict(blocked, scope="full"))
                reads.clear()
                self.assertEqual(handler(blocked), ("denied", None, None))
                self.assertEqual(handler(blocked), ("denied", None, None))
                self.assertEqual(reads, [])

    def test_distinct_observations_and_independent_factories(self):
        traces = tuple(trace for trace, _ in WITNESSES.values()) + ("aaBa", "AB.bB", "bBAA")
        for sample in SAMPLES:
            signatures = {tuple(self.replay(code, trace, sample) for trace in traces) for code in CODES}
            self.assertEqual(len(signatures), len(CODES))
        for code in CODES:
            keys, rows = load_sample(SAMPLES[0])
            # Simultaneously live sessions have identical input keys and disjoint rows.
            other = {k: ("other-" + v[0], v[1] + 1) for k, v in rows.items()}
            left = make(code, lambda b, r, rows=rows: rows[b, r])
            right = make(code, lambda b, r, other=other: other[b, r])
            for ch in "aAbBa.a":
                buyer, rank = keys["a" if ch == "." else ch]
                request = {"buyer": buyer, "rank": rank, "scope": "blocked" if ch == "." else "full"}
                x, y = left(request), right(request)
                if ch == ".":
                    self.assertEqual(x, ("denied", None, None))
                    self.assertEqual(x, y)
                else:
                    self.assertEqual(y, ("ok", x[1] + 1, None if x[2] is None else "other-" + x[2]))


if __name__ == "__main__":
    unittest.main()

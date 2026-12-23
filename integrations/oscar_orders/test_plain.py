import unittest
from itertools import product

from integrations.oscar_orders.plain import run

PAIR = [
    [
        {"buyer": "fern", "order": "j9", "minute": 45, "pence": 530},
        {"buyer": "fern", "order": "u1", "minute": 10, "pence": 775},
    ],
    [
        {"buyer": "pine", "order": "c2", "minute": 52, "pence": 530},
        {"buyer": "pine", "order": "p4", "minute": 12, "pence": 1999},
    ],
]
ANSWERS = {
    ("fern", 1): (530, "j9"),
    ("fern", 2): (775, "u1"),
    ("pine", 1): (530, "c2"),
    ("pine", 2): (1999, "p4"),
}
DOWN = ("unavailable", None, None)
DENIED = ("denied", None, None)


def simulate(change=lambda path, answer: answer):
    history = []

    def factory():
        path = []
        history.append(path)

        def handle(request):
            buyer, rank, scope = (request[k] for k in ("buyer", "rank", "scope"))
            path.append((buyer, rank, scope))
            answer = ("ok", *ANSWERS[buyer, rank]) if scope == "full" else DENIED
            return change(path, answer)

        return handle

    return run(PAIR, factory), history


class PlainTests(unittest.TestCase):
    def test_schedule(self):
        result, paths = simulate()
        self.assertEqual(result, {"full": "pass", "reply": "pass", "calls": 44, "planned": 44})
        self.assertEqual(len(paths), 28)
        self.assertEqual(paths[:14], paths[14:])
        self.assertEqual(list(map(len, paths[:14])), [1] * 8 + [2] * 4 + [3] * 2)
        singles = product(("fern", "pine"), (1, 2), ("full", "blocked"))
        self.assertCountEqual((p[0] for p in paths[:8]), singles)
        changes = [
            tuple(x != y for x, y in zip(a, b, strict=False))
            for p in paths[8:14]
            for a, b in zip(p, p[1:], strict=False)
        ]
        self.assertCountEqual(changes, product((False, True), repeat=3))

    def test_equal_amount_wrong_order(self):
        result, _ = simulate(lambda p, a: ("ok", 530, "c2") if a[2] == "j9" else a)
        self.assertEqual(result, {"full": "fail", "reply": "pass", "calls": 44, "planned": 44})

    def test_missing_origin(self):
        result, _ = simulate(lambda p, a: (*a[:2], None))
        self.assertEqual(result, {"full": "review", "reply": "pass", "calls": 44, "planned": 44})

    def test_wrong_replies(self):
        for target, bad in [
            (DENIED, ("ok", 530, "j9")),
            (("ok", 775, "u1"), DENIED),
            (("ok", 530, "c2"), ("ok", 531, "c2")),
        ]:
            with self.subTest(bad=bad):
                result, _ = simulate(lambda p, a, bad=bad, target=target: bad if a == target else a)
                self.assertEqual(result, {"full": "fail", "reply": "fail", "calls": 44, "planned": 44})

    def test_outage_ends_only_current_path(self):
        result, paths = simulate(lambda p, a: DOWN if len(p) == 2 else a)
        self.assertEqual(result, {"full": "review", "reply": "review", "calls": 40, "planned": 44})
        self.assertEqual(len(paths), 28)
        self.assertTrue(all(len(p) <= 2 for p in paths))

    def test_fail_precedes_review(self):
        def change(path, answer):
            if len(path) == 2:
                return DOWN
            return DENIED if answer[2] == "j9" else answer

        result, _ = simulate(change)
        self.assertEqual(result, {"full": "fail", "reply": "fail", "calls": 40, "planned": 44})

    def test_independent_verdicts_on_stateful_path(self):
        def change(path, answer):
            if len(path) == 3 and answer[2] == "c2":
                return "ok", 530, "j9"
            return DOWN if answer[2] == "j9" else answer

        result, _ = simulate(change)
        self.assertEqual((result["full"], result["reply"]), ("fail", "review"))


if __name__ == "__main__":
    unittest.main()

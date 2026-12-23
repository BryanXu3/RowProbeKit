"""Synthetic smoke test. No candidate service or real invoices needed."""

import unittest

from integrations.oscar_orders.adapter import adapt, make_trial

PAIR = [
    [
        {"buyer": "x", "order": "xN", "minute": 80, "pence": 790},
        {"buyer": "x", "order": "xP", "minute": 30, "pence": 211},
    ],
    [
        {"buyer": "y", "order": "yN", "minute": 99, "pence": 790},
        {"buyer": "y", "order": "yP", "minute": 72, "pence": 632},
    ],
]
ANSWERS = {("x", 1): (790, "xN"), ("x", 2): (211, "xP"), ("y", 1): (790, "yN"), ("y", 2): (632, "yP")}


def capture(trial, mode):
    sessions = []

    def factory():
        calls = []
        sessions.append(calls)

        def lookup(request):
            assert set(request) == {"buyer", "rank", "scope"}
            calls.append(request)
            if mode == "offline":
                return "unavailable", None, None
            if request["scope"] == "blocked":
                return "denied", None, None
            pence, origin = ANSWERS[request["buyer"], request["rank"]]
            if mode == "missing":
                origin = None
            if mode == "other" and len(calls) > 1 and origin == "yN":
                origin = "xN"  # Equal value, independent source mismatch.
            return "ok", pence, origin

        return lookup

    log = trial.capture(mode, adapt(factory))
    assert len(sessions) == 28
    assert sum(map(len, sessions)) == (28 if mode == "offline" else 44)
    return log


class TestInvoice(unittest.TestCase):
    def test_trial(self):
        trial = make_trial(PAIR)
        self.assertEqual([len(p) for p in trial.paths], [1] * 8 + [2] * 4 + [3] * 2)
        self.assertEqual(trial.calls_per_pass, 22)
        ref = capture(trial, "control")
        self.assertEqual(trial.assess(ref, capture(trial, "good"))["verdict"], "pass")
        other = capture(trial, "other")
        self.assertEqual(trial.assess(ref, other)["verdict"], "fail")
        self.assertEqual(trial.assess(ref, other, outputs_only=True)["verdict"], "pass")
        for mode in ("missing", "offline"):
            self.assertEqual(trial.assess(ref, capture(trial, mode))["verdict"], "review")


if __name__ == "__main__":
    unittest.main()

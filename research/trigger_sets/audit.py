"""Independent order oracle. No HistoryTrial, isolation or report helpers."""

from collections import Counter
from hashlib import sha256
from pathlib import Path

from integrations.oscar_orders.business import Sample, asset
from integrations.oscar_orders.variants import CODES, make
from research.session_boundaries.design import designs

ROOT = Path(__file__).resolve().parents[2]
INPUTS = {
    "integrations/oscar_orders/frozen.json": "a091f2c7970ebfea2eff44ce0f2ea0b0d26aea6051a5b03066cf53c6c9c382a0",
    "research/session_boundaries/design.py": "740d86359514f94bda1a0d641a76271abcfd66691cc44e2e516d9f22703f6a1a",
}


def check(ok, message):
    if not ok:
        raise ValueError(message)


class Orders:
    def __init__(self):
        for name, expected in INPUTS.items():
            check(sha256((ROOT / name).read_bytes()).hexdigest() == expected, "Fixture lock changed")
        self.pair = Sample().pair("matched", 1)
        self.expected = {}
        self.requests = {}
        self.rows = {}
        for buyer, bills in zip("AB", self.pair, strict=True):
            for rank, bill in enumerate(bills, start=1):
                self.rows[bill["buyer"], rank] = bill["order"], bill["pence"]
                for token, scope in (("D", "blocked"), ("F", "full")):
                    label = f"{buyer}{rank}{token}"
                    self.requests[label] = {"buyer": bill["buyer"], "rank": rank, "scope": scope}
                    self.expected[label] = (
                        ("denied", None, None) if token == "D" else ("ok", bill["pence"], bill["order"])
                    )

    def lookup(self, buyer, rank):
        return self.rows[buyer, rank]

    def first(self, code, path):
        """Use the ledger as reference and compare two fresh raw handlers."""
        one, two = make(code, self.lookup), make(code, self.lookup)
        first = None
        for position, alias in enumerate(path, 1):
            actual = one(self.requests[alias])
            check(actual == two(self.requests[alias]), "Nonrepeating order fixture")
            if first is None and actual != self.expected[alias]:
                missing = actual[0] == "ok" and actual[2] is None
                if missing:
                    check(actual[:2] == self.expected[alias][:2], "Gap also changes visible content")
                first = ("review" if missing else "fail", position, actual)
        return first or ("pass", 0, None)


def subsets(word):
    """Keep earliest positions for baseline tie breaking. Never drop the last index."""
    positions = {}
    for mask in range(1 << (len(word) - 1)):
        indices = tuple(i for i in range(len(word) - 1) if mask & (1 << i))
        subsequence = tuple(word[i] for i in indices) + word[-1:]
        positions[subsequence] = min(positions.get(subsequence, indices), indices)
    return sorted(positions, key=lambda p: (len(p), positions[p]))


def minima(same):
    # Expand the proper subsets of each match, independently of the library's
    # ordered two-pointer comparison. Single-deletion checks alone are unsafe.
    return {p for p in same if not same.intersection(subsets(p)[:-1])}


def oracle(orders, code, path):
    state, at, target = orders.first(code, path)
    if state != "fail":
        return {"state": state}
    prefix = path[:at]
    outcomes = {}
    for word in subsets(prefix):
        status, i, actual = orders.first(code, word)
        if status == "fail":
            status = "earlier" if i < len(word) else "same" if actual == target else "different"
        check(status != "review", "Unexpected gap in fault fixture")
        outcomes[word] = status
    same = {p for p in outcomes if outcomes[p] == "same"}
    minimal = minima(same)
    shrink = next(p for p in outcomes if p in same)
    shortest = {p for p in same if len(p) == len(shrink)}
    required = Counter(shrink[:-1])
    for word in same:
        required &= Counter(word[:-1])
    check(prefix in same and shortest <= minimal, "Invalid endpoint family")

    # Every frozen handler treats blocked aliases identically. Collapse them
    # only for a sensitivity check and verify that observed labels agree.
    grouped = {}
    for word, status in outcomes.items():
        key = tuple("D" if a.endswith("D") else a for a in word)
        check(grouped.setdefault(key, status) == status, "Denial labels are not interchangeable")
    pooled = minima({p for p in grouped if grouped[p] == "same"})
    controls = {}
    for longer, status in outcomes.items():
        for i in range(len(longer) - 1):
            shorter = longer[:i] + longer[i + 1 :]
            if status == "same":
                controls.setdefault((longer, shorter, "drop", outcomes[shorter]), []).append(i + 1)
            if shorter in same:
                controls.setdefault((shorter, longer, "add", status), []).append(i + 1)
    return {
        "state": state,
        "prefix": prefix,
        "outcomes": outcomes,
        "minimal": minimal,
        "shortest": shortest,
        "required": required,
        "shrink": shrink,
        "controls": controls,
        "masked": any(edit == "add" and status == "pass" for _, _, edit, status in controls),
        "pooled_multiple": len(pooled) > 1,
    }


def compare(expected, actual, legacy):
    check(actual.report == legacy.report, "Original reports differ")
    if expected["state"] != "fail":
        reason = "incomplete" if expected["state"] == "review" else "no_failure"
        check(actual.reason == legacy.reason == reason, "Control status differs")
        check(not actual.sequences and not legacy.sequence, "Control produced a witness")
        return
    check(actual.complete and legacy.reason == "confirmed", "Missing confirmation")
    check(actual.prefix == legacy.prefix == expected["prefix"], "Different first failure")
    check(legacy.sequence == expected["shrink"], "Different first shortest path")
    check(legacy.tested == actual.tested == len(expected["outcomes"]), "Different search size")
    check({r.path: r.outcome for r in actual.sequences} == expected["outcomes"], "Outcome disagreement")
    check(set(actual.minimal) == expected["minimal"], "Minimality disagreement")
    check(set(actual.shortest) == expected["shortest"], "Shortest disagreement")
    check(Counter(actual.required) == expected["required"], "Common action disagreement")
    observed = {
        (tuple(r["from"]), tuple(r["to"]), r["edit"], r["outcome"]): r["positions"] for r in actual.controls
    }
    check(observed == expected["controls"], "One-edit controls disagree")


def stratify(orders, rerun):
    suites = [suite for _, _, suite, _ in designs()]
    paths = sorted({path for suite in suites for path in suite})
    check(len(suites) == 512 and len(paths) == 1024, "Changed session population")
    truth = asset("truth.json")
    columns = (
        "pass",
        "review",
        "fail",
        "cold",
        "minimal",
        "multiple",
        "pooled_multiple",
        "unequal",
        "masked",
        "different",
        "earlier",
        "checked",
    )
    by_handler = {}
    totals = Counter()
    for code in CODES:
        counts, strata = Counter(), set()
        for path in paths:
            result = oracle(orders, code, path)
            state = result["state"]
            check(state in ("pass", truth[code]["kind"]), "Unexpected fixture role")
            counts[state] += 1
            flags = {}
            if state == "fail":
                counts["minimal"] += len(result["minimal"])
                flags = {
                    "cold": len(result["shrink"]) == 1,
                    "multiple": len(result["minimal"]) > 1,
                    "pooled_multiple": result["pooled_multiple"],
                    "unequal": result["minimal"] != result["shortest"],
                    "masked": result["masked"],
                    "different": "different" in result["outcomes"].values(),
                    "earlier": "earlier" in result["outcomes"].values(),
                }
                counts.update({key: int(value) for key, value in flags.items()})
            key = state, tuple(flags.values())
            if key not in strata:
                actual, legacy = rerun(code, path)
                compare(result, actual, legacy)
                counts["checked"] += 1
                strata.add(key)
        by_handler[code] = {k: counts[k] for k in columns}
        totals.update(by_handler[code])
    return {
        "suites": len(suites),
        "paths": len(paths),
        "handlers": len(CODES),
        "pairs": len(paths) * len(CODES),
        **totals,
        "missed_by_single": totals["minimal"] - totals["fail"],
    }, by_handler

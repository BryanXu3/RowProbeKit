"""Enumerate fresh, reset-delimited sessions of the frozen in-memory fixtures."""

import json
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

from solver import FORMAT, check

from integrations.oscar_orders.business import Sample, asset
from integrations.oscar_orders.variants import CODES, make
from research.session_boundaries.design import designs
from rowprobekit.history_spec import MAX_LENGTH

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
MENU = tuple("A1F A1D A2F A2D B1F B1D B2F B2D".split())
COLD = tuple((x,) for x in MENU)
ALPHABET = tuple(sorted({"A1D", *(x for x in MENU if x.endswith("F"))}))
LOCK = {
    "integrations/oscar_orders/frozen.json": "a091f2c7970ebfea2eff44ce0f2ea0b0d26aea6051a5b03066cf53c6c9c382a0",
    "research/session_boundaries/design.py": "740d86359514f94bda1a0d641a76271abcfd66691cc44e2e516d9f22703f6a1a",
    "research/session_boundaries/results.json": "6ffa00fd6c3f7403ad2e9d9162b2ce8acfb6da3f88a866d5a121d9c4ac080da5",
}


def inputs():
    for name, digest in LOCK.items():
        check(sha256((ROOT / name).read_bytes()).hexdigest() == digest, f"Changed input: {name}")
    sample = Sample()  # Checks all entries of frozen.json, including the executable fixtures.
    check(MAX_LENGTH == 8, "Harness bound changed")
    truth = asset("truth.json")
    roles = {
        role: [code for code in CODES if truth[code]["kind"] == kind]
        for role, kind in (("faults", "fail"), ("clean", "pass"), ("gaps", "review"))
    }
    check([len(group) for group in roles.values()] == [9, 3, 2], "Fixture roles changed")
    return sample, roles


def normalize(path):
    # In the pinned handler, all denials take the same early return before reading buyer or rank.
    return tuple("A1D" if s.endswith("D") else s for s in path)


def fold(cell):
    return "1" if "1" in cell else "?" if "?" in cell else "0"


class Ledger:
    def __init__(self, pair):
        self.rows = {}
        self.requests = {}
        self.expected = {}
        for step in MENU:
            buyer, rank, access = step
            bill = pair["AB".index(buyer)][int(rank) - 1]
            key = bill["buyer"], int(rank)
            self.rows[key] = bill["order"], bill["pence"]
            self.requests[step] = {
                "buyer": key[0],
                "rank": key[1],
                "scope": "full" if access == "F" else "blocked",
            }
            self.expected[step] = (
                ("ok", bill["pence"], bill["order"]) if access == "F" else ("denied", None, None)
            )

    def lookup(self, buyer, rank):
        return self.rows[buyer, rank]

    def observe(self, path):
        """Two fresh handlers per version, no early exits on failure."""
        requests = tuple(self.requests[s] for s in path)
        expected = tuple(self.expected[s] for s in path)
        observations = {}
        for code in CODES:
            one, two = make(code, self.lookup), make(code, self.lookup)
            symbols = []
            for request, target in zip(requests, expected, strict=True):
                actual = one(request)
                if actual != two(request):
                    raise ValueError(f"Nonrepeating trace for {path} in {code}")
                if actual == target:
                    symbols.append("0")
                elif actual[0] == "ok" and actual[:2] == target[:2] and actual[2] is None:
                    symbols.append("?")
                else:
                    symbols.append("1")
            observations[code] = "".join(symbols)
        return observations


def partition(signatures, width):
    """Equal binary partitions relative to the all-pass control have equal diagnostic utility."""
    ids = {"0" * width: 0}
    return tuple(ids.setdefault(value, len(ids)) for value in signatures)


def matrix(roles, level, cold, representatives):
    paths = []
    for required, data in ((True, cold), (False, representatives)):
        for path, cells in data:
            values = cells if level == "step" else {name: fold(cell) for name, cell in cells.items()}
            paths.append({"steps": list(path), "required": required, "verdicts": values})
    return {"format": FORMAT, "level": level, **roles, "paths": paths}


def enumerate_paths(ledger, roles):
    """Keep the shortest lexicographic witness for each profile and count the entire population."""
    packed = [(seed, rotation, suite) for seed, rotation, suite, _ in designs()]
    needed = {normalize(p) for _, _, suite in packed for p in suite}
    cold = [(p, ledger.observe(p)) for p in COLD]
    faults = roles["faults"]
    pending = [code for code in faults if not any(cells[code] == "1" for _, cells in cold)]
    check(len(pending) == 7, "Unexpected cold controls")
    known, path_rows, step_rows = {}, {}, {}
    stats = []
    receipt = sha256()
    for k in range(1, MAX_LENGTH + 1):
        profiles, raw, reviews, separations = Counter(), Counter(), Counter(), Counter()
        for path in product(ALPHABET, repeat=k):
            cells = ledger.observe(path)
            if k <= 4 or path in needed:
                known[path] = cells
            check(all(cells[c] == "0" * k for c in roles["clean"]), "Incorrect clean control")
            check(all("1" not in cells[c] for c in roles["gaps"]), "Gap counted as failure")
            check(all("?" not in cells[c] for c in faults), "Unexpected gap on fault")
            receipt.update("".join(cells[c] for c in CODES).encode("ascii"))
            signature = "".join(fold(cells[c]) for c in faults)
            weight = 4 ** path.count("A1D")
            profiles[signature] += 1
            raw[signature] += weight
            for code in roles["gaps"]:
                reviews[code] += weight * ("?" in cells[code])
            if k > 1:
                path_rows.setdefault(signature, (path, cells))
                key = partition((cells[c] for c in pending), k)
                step_rows.setdefault(key, (path, cells))
                if "0" not in signature:
                    ties = sum(n * (n - 1) // 2 for n in Counter(key).values())
                    separations[str(36 - ties)] += weight
        check(sum(raw.values()) == 8**k and sum(profiles.values()) == 5**k, "Missing paths")
        stats.append(
            {
                "length": k,
                "canonical": sum(profiles.values()),
                "represented": sum(raw.values()),
                "canonical_signatures": dict(profiles),
                "raw_signatures": dict(raw),
                "raw_review_paths": dict(reviews),
                "raw_all_detected_by_step_separations": dict(separations),
            }
        )
    for path, cells in cold:
        check(known[normalize(path)] == cells, "Denial substitution changed a cold trace")
    catalog = {
        "menu": list(MENU),
        "canonical_alphabet": list(ALPHABET),
        "cohort": "matched",
        "pair": 1,
        "repeats": 2,
        "order": list(CODES),
        "digest": receipt.hexdigest(),
        "canonical_paths": sum(s["canonical"] for s in stats),
        "represented_paths": sum(s["represented"] for s in stats),
        "canonical_calls_per_version_per_pass": sum(s["canonical"] * s["length"] for s in stats),
        "by_length": stats,
    }
    return (
        catalog,
        matrix(roles, "path", cold, path_rows.values()),
        matrix(roles, "step", cold, step_rows.values()),
        known,
        packed,
    )


def encoded(name, data):
    """Stable files, one measured row per line for the two dense matrices."""
    if name in ("matrix.json", "steps.json"):
        header = {k: v for k, v in data.items() if k != "paths"}
        rows = ",\n".join("    " + json.dumps(row, sort_keys=True) for row in data["paths"])
        return json.dumps(header, indent=2, sort_keys=True)[:-2] + ',\n  "paths": [\n' + rows + "\n  ]\n}\n"
    return json.dumps(data, indent=2, sort_keys=True) + "\n"

"""Independent certificate checker. Imports neither RowProbeKit nor the optimization code.

The quick pass enumerates affordable subsets and directly compares columns of response
strings. --deep also re-creates the two candidate matrices from the pinned handlers.
"""

import argparse
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import combinations, product
from math import comb
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parents[1] / "integrations" / "oscar_orders"
ALL = tuple("A1F A1D A2F A2D B1F B1D B2F B2D".split())
COLD = tuple((x,) for x in ALL)
LETTERS = ("A1D", "A1F", "A2F", "B1F", "B2F")
DENIALS = ("B2D", "A2D", "B1D", "A1D")
FILES = ("catalog.json", "matrix.json", "steps.json", "results.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    require(len(dict(pairs)) == len(pairs), "Repeated JSON field")
    return dict(pairs)


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def equal(actual, expected, label):
    def encoded(obj):
        return json.dumps(obj, sort_keys=True, allow_nan=False)

    require(encoded(actual) == encoded(expected), f"{label} does not match")


class Oracle:
    def __init__(self):
        pinned = "a091f2c7970ebfea2eff44ce0f2ea0b0d26aea6051a5b03066cf53c6c9c382a0"
        lock = FIXTURES / "frozen.json"
        require(sha256(lock.read_bytes()).hexdigest() == pinned, "Wrong fixture manifest")
        for name, expected in read(lock).items():
            require(sha256((FIXTURES / name).read_bytes()).hexdigest() == expected, f"Changed {name}")
        sys.path.insert(0, str(FIXTURES))
        from variants import make

        self.make = make
        labels = read(FIXTURES / "truth.json")
        self.codes = tuple(sorted(labels))
        self.groups = {
            role: [c for c in self.codes if labels[c]["kind"] == kind]
            for role, kind in (("faults", "fail"), ("clean", "pass"), ("gaps", "review"))
        }
        data = read(FIXTURES / "sample.json")
        buyers = dict(zip("AB", data["cohorts"]["matched"][0], strict=True))
        self.orders = {}
        for buyer in buyers.values():
            orders = [r for r in data["orders"] if r["buyer"] == buyer]
            self.orders[buyer] = sorted(orders, key=lambda r: r["minute"], reverse=True)
        self.requests, self.answers = {}, {}
        for letter in ALL:
            who, number, permission = letter
            buyer, rank = buyers[who], int(number)
            self.requests[letter] = {
                "buyer": buyer,
                "rank": rank,
                "scope": {"D": "blocked", "F": "full"}[permission],
            }
            item = self.orders[buyer][rank - 1]
            self.answers[letter] = (
                ("ok", item["pence"], item["order"]) if permission == "F" else ("denied", None, None)
            )

    def lookup(self, buyer, rank):
        row = self.orders[buyer][rank - 1]
        return row["order"], row["pence"]

    def run(self, path):
        requests = [self.requests[letter] for letter in path]
        expected = [self.answers[letter] for letter in path]
        observations = {}
        for code in self.codes:
            run = self.make(code, self.lookup)
            symbols = []
            for request, target in zip(requests, expected, strict=True):
                status, amount, order = run(request)
                if (status, amount) != target[:2]:
                    symbol = "1"
                elif order == target[2]:
                    symbol = "0"
                elif order is None and status == "ok":
                    symbol = "?"
                else:
                    symbol = "1"
                symbols.append(symbol)
            observations[code] = "".join(symbols)
        return observations


def summarize(cells, level):
    if level == "step":
        return cells
    return {c: max(bits, key="0?1".index) for c, bits in cells.items()}


def check_matrix(data, oracle, level):
    expected = {"format": "minimum-replay/matrix-v1", "level": level, **oracle.groups}
    equal({k: v for k, v in data.items() if k != "paths"}, expected, "matrix header")
    seen = set()
    for i, row in enumerate(data["paths"]):
        path = tuple(row["steps"])
        require(path not in seen and 1 <= len(path) <= 8, "Malformed or duplicate path")
        seen.add(path)
        if i < 8:
            require(path == COLD[i], "Missing cold control")
        else:
            require(len(path) > 1 and set(path) <= set(LETTERS), "Unexpected optional path")
        cells = summarize(oracle.run(path), level)
        equal(row, {"steps": path, "verdicts": cells, "required": i < 8}, f"Replayed {path}")
    require(len(seen) >= 8, "Missing cold controls")


def count_columns(columns):
    """Use equality of complete observed strings, never test-cover masks or DP states."""
    hits = sum("1" in s for s in columns)
    separated = sum(a != b for a, b in combinations(columns, 2))
    return hits, separated


def subsets(matrix, cap):
    """All subsets up to cap, including redundant options and the empty optional subset."""
    rows = matrix["paths"]
    faults = matrix["faults"]
    checks = [tuple(row["verdicts"][code] for code in faults) for row in rows]
    base = tuple("".join(parts) for parts in zip(*checks[:8], strict=True))
    require(all(set(part) <= {"0", "1"} for seq in checks for part in seq), "Nonbinary fixture column")
    ordered = sorted(range(8, len(rows)), key=lambda i: (len(rows[i]["steps"]), rows[i]["steps"]))

    def walk(position, cost, subset, columns):
        yield cost, subset, count_columns(columns)
        for j in range(position, len(ordered)):
            index = ordered[j]
            next_cost = cost + len(rows[index]["steps"])
            if next_cost > cap:
                break
            augmented = tuple(x + y for x, y in zip(columns, checks[index], strict=True))
            yield from walk(j + 1, next_cost, subset + (index,), augmented)

    yield from walk(0, 8, (), base)


def certify(matrix, reports, cap):
    census = defaultdict(Counter)
    best = {job: {} for job in reports}
    for cost, subset, (hits, split) in subsets(matrix, cap):
        row = census[cost]
        row["subsets"] += 1
        row["detect_all"] += int(hits == 9)
        row["detect_and_separate_all"] += int((hits, split) == (9, 36))
        for job, table in best.items():
            rank = (-hits, 0 if job == "detect" else -split, cost, len(subset), subset)
            if cost not in table or rank < table[cost][0]:
                table[cost] = rank, hits, split
    proof = {}
    for job, report in reports.items():
        plan, frontier = report
        optimum, hits, split = min(best[job].values())
        require(hits == 9 and (job == "detect" or split == 36), "No feasible witness within bound")
        cost = optimum[2]
        rows = matrix["paths"]
        chosen = rows[:8] + [rows[i] for i in optimum[-1]]
        paths = [row["steps"] for row in chosen]
        codes = matrix["faults"] + matrix["clean"] + matrix["gaps"]
        signatures = {code: "".join(row["verdicts"][code] for row in chosen) for code in codes}
        unresolved = [
            [a, b] for a, b in combinations(matrix["faults"], 2) if signatures[a] == signatures[b]
        ]
        expected = {
            "goal": "detect" if job == "detect" else "diagnose",
            "level": matrix["level"],
            "budget": None,
            "reset_cost": 0,
            "complete": True,
            "calls": cost,
            "cost": cost,
            "sessions": len(paths),
            "detected": hits,
            "separated": split,
            "missed": [],
            "unresolved": unresolved,
            "paths": paths,
            "signatures": signatures,
            "reviews": [code for code in codes if "?" in signatures[code]],
        }
        equal(plan, expected, f"{job} witness")
        budgets = []
        for limit in range(8, cost + 1):
            winner, found, separated = min(value for fee, value in best[job].items() if fee <= limit)
            budgets.append(
                {
                    "budget": limit,
                    "calls": winner[2],
                    "sessions": 8 + winner[3],
                    "detected": found,
                    "separated": separated,
                }
            )
        equal(frontier, budgets, f"{job} frontier")
        key = "detect_all" if job == "detect" else "detect_and_separate_all"
        proof[job] = {
            "minimum_calls": cost,
            "cheaper_representative_subsets": sum(v["subsets"] for fee, v in census.items() if fee < cost),
            "successful_cheaper_subsets": sum(v[key] for fee, v in census.items() if fee < cost),
            "successful_minimum_subsets": census[cost][key],
        }
        require(proof[job]["successful_cheaper_subsets"] == 0, "Found a cheaper witness")
    return {
        "matrix_rows": len(matrix["paths"]),
        "at_exact_cost": {str(k): dict(row) for k, row in sorted(census.items())},
        "bounds": proof,
    }


def inspect_population(oracle, catalog, matrices):
    """Reconstruct shortest witnesses using independently graded, mixed-denial representatives."""
    faults = oracle.groups["faults"]
    cold = [oracle.run(p) for p in COLD]
    initial = {c: "".join(row[c] for row in cold) for c in faults}
    indistinct = [c for c in faults if "1" not in initial[c]]
    require(len(indistinct) == 7, "Changed cold partition")
    first_path, first_step, stats = {}, {}, []
    receipt = sha256()
    for k in range(1, 9):
        signatures, weighted, gaps, split = Counter(), Counter(), Counter(), Counter()
        for word in product(LETTERS, repeat=k):
            # Every D after normalization is A1D. Rotate its alias by position here.
            alias = tuple(DENIALS[i % 4] if s == "A1D" else s for i, s in enumerate(word))
            cells = oracle.run(alias)
            receipt.update("".join(cells[c] for c in oracle.codes).encode("ascii"))
            require(all(cells[c] == "0" * k for c in oracle.groups["clean"]), "Clean mismatch")
            require(all("1" not in cells[c] for c in oracle.groups["gaps"]), "Gap mismatch")
            require(all("?" not in cells[c] for c in faults), "Ambiguous failure")
            pattern = "".join("1" if "1" in cells[c] else "0" for c in faults)
            signatures[pattern] += 1
            copies = 1 << (2 * sum(1 for x in word if x.endswith("D")))
            weighted[pattern] += copies
            for code in oracle.groups["gaps"]:
                gaps[code] += copies if "?" in cells[code] else 0
            if pattern == "1" * 9:
                split[str(count_columns([initial[c] + cells[c] for c in faults])[1])] += copies
            if k > 1:
                first_path.setdefault(pattern, word)
                words = [cells[c] for c in indistinct] + ["0" * k]
                tied_pairs = tuple(a == b for a, b in combinations(words, 2))
                first_step.setdefault(tied_pairs, word)
        require(sum(weighted.values()) == 8**k, "Alias multiplicity mismatch")
        stats.append(
            {
                "length": k,
                "canonical": 5**k,
                "represented": 8**k,
                "canonical_signatures": signatures,
                "raw_signatures": weighted,
                "raw_review_paths": gaps,
                "raw_all_detected_by_step_separations": split,
            }
        )
    for key, paths in (("path", first_path), ("step", first_step)):
        actual = [tuple(row["steps"]) for row in matrices[key]["paths"]]
        equal(actual, list(COLD) + list(paths.values()), f"{key} representatives")
    expected = {
        "menu": ALL,
        "canonical_alphabet": LETTERS,
        "cohort": "matched",
        "pair": 1,
        "repeats": 2,
        "order": oracle.codes,
        "digest": receipt.hexdigest(),
        "canonical_paths": sum(5**i for i in range(1, 9)),
        "represented_paths": sum(8**i for i in range(1, 9)),
        "canonical_calls_per_version_per_pass": sum(i * 5**i for i in range(1, 9)),
        "by_length": stats,
    }
    equal(catalog, expected, "complete path population")


def uniform_counts(catalog, path_matrix, saved):
    """Count ordered draws then divide by two, using complete strings instead of masks."""
    cold = path_matrix["paths"][:8]
    baseline = tuple("".join(r["verdicts"][c] for r in cold) for c in path_matrix["faults"])
    four, five, six, seven = catalog["by_length"][3:7]
    total = hits = full = 0
    for a, na in four["raw_signatures"].items():
        for b, nb in five["raw_signatures"].items():
            for c, nc in five["raw_signatures"].items():
                ways = na * nb * (nc - (b == c))
                total += ways
                observed = [x + y + z + w for x, y, z, w in zip(baseline, a, b, c, strict=True)]
                if all("1" in word for word in observed):
                    hits += ways
                    full += ways * (len(set(observed)) == len(observed))
    require(total == 2 * 8**4 * comb(8**5, 2) and hits % 2 == full % 2 == 0, "Draw count mismatch")
    expected = {
        "diagnose": {
            "extra_lengths": [4, 5, 5],
            "suites": total // 2,
            "detect_all": hits // 2,
            "detect_and_separate_all": full // 2,
        },
        "detect": {
            "extra_lengths": [6],
            "suites": 8**6,
            "detect_all": six["raw_signatures"]["1" * 9],
            "detect_and_separate_all": 0,
        },
        "step": {
            "extra_lengths": [7],
            "suites": 8**7,
            "detect_all": seven["raw_signatures"]["1" * 9],
            "detect_and_separate_all": seven["raw_all_detected_by_step_separations"]["36"],
        },
    }
    equal(saved, expected, "same-shape counts")


def audit(directory, deep):
    oracle = Oracle()
    catalog, pm, sm, results = (read(directory / name) for name in FILES)
    matrices = {"path": pm, "step": sm}
    for level, matrix in matrices.items():
        check_matrix(matrix, oracle, level)
    if deep:
        inspect_population(oracle, catalog, matrices)
    uniform_counts(catalog, pm, results["same_shape_uniform"])
    receipt = {"sha256": {name: sha256((directory / name).read_bytes()).hexdigest() for name in FILES}}
    for level, cap, names in (("path", 22, ("detect", "diagnose")), ("step", 15, ("step",))):
        jobs = {name: (results["plans"][name], results["budgets"][name]) for name in names}
        receipt[level] = certify(matrices[level], jobs, cap)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--directory", type=Path, default=HERE, help="where to read the four data files")
    parser.add_argument("--deep", action="store_true", help="also regenerate the full canonical population")
    parser.add_argument(
        "--json", action="store_true", help="print a fresh certificate instead of comparing"
    )
    args = parser.parse_args()
    proof = audit(args.directory, args.deep)
    if args.json:
        print(json.dumps(proof, indent=2, sort_keys=True))
        return
    equal(proof, read(args.directory / "certificate.json"), "certificate")
    if args.deep:
        print("Reconstructed all 488,280 normalized paths with rotating denial aliases.")
    for level in ("path", "step"):
        for job, bound in proof[level]["bounds"].items():
            print(
                f"{job:8}  {bound['minimum_calls']} calls. No cheaper success in "
                f"{bound['cheaper_representative_subsets']:,} representative subsets."
            )
    print("Verified exact frontiers, winner signatures and same-shape counts.")


if __name__ == "__main__":
    main()

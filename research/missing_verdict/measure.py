"""Exhaust the frozen session space with fresh measurements of repeated disagreements."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations, product
from math import comb
from pathlib import Path

from catalog import ALPHABET, COLD, MENU, Ledger, inputs
from erase import FORMAT, evaluate, read, require
from native import GROUPS, capture, trial_for

from integrations.oscar_orders.variants import CODES
from rowprobekit import canonical

HERE = Path(__file__).resolve().parent
PRIOR = HERE.parent / "minimum_replay"
PINS = {
    "results.json": "665ae4cb2d2fcee15579ac82ba0e41939138608b30f2cbaaaa1df25e637d9602",
    "catalog.json": "32ba69e884875a5264968933b38d2195774b9635683a0099576623dc906ee2b0",
    "catalog.py": "8db13dd3b8cbf7d665973541d91faae8428c0303d86c1178e7b712e40db3a2ae",
    "native.py": "51998d142f48fae062ae1eae6732a5a9fd740f43208c8f4087523e805d52b4be",
}
PENDING = ("v01", "v05", "v06", "v08", "v10", "v13", "v14")
FOUR = ("v05", "v06", "v10", "v14")
PAIRS = tuple(combinations(range(len(PENDING) + 1), 2))
ALL = (1 << len(PAIRS)) - 1
DETECT = (1 << len(PENDING)) - 1
CORE = sum(1 << PENDING.index(c) for c in FOUR)


def setup():
    for name, expected in PINS.items():
        require(sha256((PRIOR / name).read_bytes()).hexdigest() == expected, f"Prior input changed: {name}")
    sample, roles = inputs()
    nominal = read(PRIOR / "results.json")["plans"]["step"]
    require(tuple(tuple(p) for p in nominal["paths"][:8]) == COLD, "Cold controls changed")
    cold = {"clean": "0" * 8}
    cold.update({c: nominal["signatures"][c][:8] for c in roles["faults"]})
    for a, b in combinations(cold, 2):
        distance = sum(i != j for i, j in zip(cold[a], cold[b], strict=True))
        residual = all(c in (*PENDING, "clean") for c in (a, b))
        require(distance == 0 if residual else distance >= 2, "Wrong residual columns")
    return sample, roles, nominal


def profile(cells):
    """Each bit is a pair requirement. Keep counts of zero, one and two or more separately."""
    values = [0, *(int(cells[c], 2) for c in PENDING)]
    once = twice = 0
    for i, (a, b) in enumerate(PAIRS):
        distance = (values[a] ^ values[b]).bit_count()
        if distance:
            once |= 1 << i
        if distance >= 2:
            twice |= 1 << i
    return once, twice


def combine(left, right):
    a, b = left
    c, d = right
    return a | c, b | d | (a & c)


def points(key):
    return sum((mask & CORE).bit_count() for mask in key)


@dataclass
class Group:
    first: tuple[str, ...]
    raw: int = 0
    canonical: int = 0


def population(ledger, roles):
    """No partition representatives from the original reduction are used."""
    receipt = sha256()
    shortest, layers, counts = {}, {}, []
    for k in range(1, 9):
        grouped = {}
        histogram = Counter()
        for word in product(ALPHABET, repeat=k):
            cells = ledger.observe(word)
            require(all(cells[c] == "0" * k for c in roles["clean"]), "Incorrect clean control")
            require(all("1" not in cells[c] for c in roles["gaps"]), "Failed review control")
            require(all("?" not in cells[c] for c in roles["faults"]), "Ambiguous fault column")
            receipt.update("".join(cells[c] for c in CODES).encode("ascii"))
            key = profile(cells)
            weight = 4 ** word.count("A1D")
            entry = grouped.setdefault(key, Group(word))
            entry.raw += weight
            entry.canonical += 1
            histogram[str(points(key))] += weight
            if k > 1:
                shortest.setdefault(key, word)
        raw = sum(item.raw for item in grouped.values())
        normalized = sum(item.canonical for item in grouped.values())
        require((raw, normalized) == (8**k, 5**k), "Incomplete population")
        layers[k] = grouped
        counts.append(
            {
                "length": k,
                "canonical": normalized,
                "represented": raw,
                "profiles": len(grouped),
                "four_counts": dict(histogram),
                "maximum_four_score": max(map(int, histogram)),
            }
        )
    digest = receipt.hexdigest()
    require(digest == read(PRIOR / "catalog.json")["digest"], "Frozen traces differ from prior experiment")
    return (
        shortest,
        layers,
        {
            "digest": digest,
            "canonical_paths": sum(r["canonical"] for r in counts),
            "represented_paths": sum(r["represented"] for r in counts),
            "nominal_partitions": len({key[0] for key in shortest}),
            "erasure_profiles": len(shortest),
            "by_length": counts,
        },
    )


def optimize(shortest, initial=(0, 0), limit=14):
    """Search the relaxation with full-price repetitions. Do not assume the four-column bound."""
    rows = sorted((len(path), path, key) for key, path in shortest.items() if key != (0, 0))

    def generate(start, remaining, state, selected):
        if remaining == 0:
            yield state[1], selected
            return
        for j in range(start, len(rows)):
            cost, path, offer = rows[j]
            if cost > remaining:
                break
            if remaining - cost == 1:
                continue
            yield from generate(j, remaining - cost, combine(state, offer), selected + (path,))

    census = []
    for budget in range(limit + 1):
        visited = successes = 0
        best = None
        by_shape = {}
        for twice, selected in generate(0, budget, initial, ()):
            visited += 1
            if twice == ALL:
                successes += 1
                candidate = len(selected), tuple((len(p), p) for p in selected)
                shape = tuple(map(len, selected))
                if shape not in by_shape or selected < by_shape[shape]:
                    by_shape[shape] = selected
                if best is None or candidate < best:
                    best = candidate
        census.append({"extra_calls": budget, "profile_multisets": visited, "successful": successes})
        if best is not None:
            paths = tuple(p for _, p in best[1])
            require(len(set(paths)) == len(paths), "Relaxed witness needs an explicit native realization")
            return paths, census, by_shape
    raise ValueError("No feasible witness under the declared upper bound")


def raw_counts(layers, extra, initial):
    """Use all raw path multiplicities at each length. Equal lengths give unordered distinct pairs."""
    require(extra == 12, "Update the two-session census if the four-column lower bound changes")
    by_shape = []
    for a, b in ((4, 8), (5, 7), (6, 6)):
        left, right = layers[a], layers[b]
        joint = total = hits = 0
        for x, first in left.items():
            for y, second in right.items():
                if a == b and x > y:
                    continue
                ways = comb(first.raw, 2) if a == b and x == y else first.raw * second.raw
                total += ways
                _, twice = combine(x, y)
                hits += ways * (twice & DETECT == DETECT)
                joint += ways * (twice == ALL)
        require(total == (comb(8**a, 2) if a == b else 8 ** (a + b)), "Incorrect raw denominator")
        by_shape.append({"lengths": [a, b], "raw_suites": total, "detect_all": hits, "diagnose_all": joint})
    additions = sum(group.raw for key, group in layers[6].items() if combine(initial, key)[1] == ALL)
    return {
        "replanned": by_shape,
        "retained": {"length": 6, "raw_additions": 8**6, "diagnose_all": additions},
    }


def neighbor(ledger, paths):
    """First one-call substitution preserving permission and all nominal residual separations."""
    require(len(paths) == 2, "Expected a two-session optimum")
    keys = [profile(ledger.observe(p)) for p in paths]
    for i, path in enumerate(paths):
        for j, old in enumerate(path):
            for step in sorted(MENU):
                if step == old or step[-1] != old[-1]:
                    continue
                changed = (*path[:j], step, *path[j + 1 :])
                candidate = profile(ledger.observe(changed))
                if candidate[0] == keys[i][0] and combine(candidate, keys[1 - i])[1] != ALL:
                    return (*paths[:i], changed, *paths[i + 1 :])
    raise ValueError("No qualifying substitution")


def select(ledger, roles, nominal):
    shortest, layers, population_stats = population(ledger, roles)
    base = tuple(nominal["paths"][-1])
    require(len(nominal["paths"]) == 9 and base[1] == "A1D", "Unexpected prior plan")
    initial = profile(ledger.observe(base))
    first, new_search, by_shape = optimize(shortest)
    # Keep the predeclared tie winner as well as the shortest-maximum-length example.
    robust = by_shape[(6, 6)]
    extension, retained_search, _ = optimize(shortest, initial, len(base))
    require(base not in extension, "Extension omitted a native reset")
    plans = {
        "nominal": (base,),
        "robust": robust,
        "lexicographic": first,
        "extension": (base, *extension),
        "repeat": (base, (base[0], "A2D", *base[2:])),
        "neighbor": neighbor(ledger, robust),
    }
    comparison = raw_counts(layers, sum(map(len, robust)), initial)
    return plans, {
        "population": population_stats,
        "search": {"robust": new_search, "extension": retained_search},
        "uniform": comparison,
    }


def direct_erasure_check(report, faults):
    """Mask the actual observed verdict and compare with every complete expected column."""
    signatures = report["signatures"]
    for erasure in report["erasures"]:
        slot = erasure["position"] - 1
        masked = {c: sig[:slot] + "?" + sig[slot + 1 :] for c, sig in signatures.items() if c in faults}
        missed = [c for c in faults if "1" not in masked[c]]
        ties = [
            [a, b]
            for a, b in combinations(faults, 2)
            if all(
                observed in ("?", expected)
                for observed, expected in zip(masked[a], signatures[b], strict=True)
            )
        ]
        require(missed == erasure["missed"] and ties == erasure["unresolved"], "Erasure verdict mismatch")


def lost_events(report, logs, faults):
    """Record the relevant actual events before hiding the verdict."""
    from integrations.oscar_orders.study import native_event

    def event(code, position):
        session, call = position["session"] - 1, position["step"] - 1
        return list(native_event(logs[code]["runs"][session]["results"][call]))

    examples = {}
    for position in report["erasures"]:
        if position["safe"]:
            continue
        n = position["position"]
        examples[str(n)] = {
            "expected": event("reference", position),
            "failures": {c: event(c, position) for c in faults if report["signatures"][c][n - 1] == "1"},
        }
    return examples


def replay(sample, roles, nominal, paths, *, oscar=False):
    """Use full captures for repeat checks, then model erasure on a single pass only."""
    shop = sample.open() if oscar else None
    plans, receipts, queries = {}, {}, {}
    for group in GROUPS:
        pair = sample.pair(group, 1)
        ledger = Ledger(pair)
        receipts[group], queries[group] = {}, {}
        for name, extra in paths.items():
            trial = trial_for(pair, extra)
            table, logs, count = capture(pair, trial, ledger.lookup)
            signatures = {c: "".join(table[p][c] for p in trial.paths) for c in CODES}
            data = {
                "format": FORMAT,
                **roles,
                "paths": list(map(list, trial.paths)),
                "signatures": signatures,
            }
            require(all("?" not in signatures[c] for c in roles["faults"]), "Ambiguous fault in capture")
            require(all("?" in signatures[c] for c in roles["gaps"]), "Missing review control")
            report = {"paths": data["paths"], "signatures": signatures, **evaluate(data)}
            report["four_scores"] = [sum(min(2, table[path][c].count("1")) for c in FOUR) for path in extra]
            direct_erasure_check(report, roles["faults"])
            if group == "matched":
                plans[name] = {**report, "lost_events": lost_events(report, logs, roles["faults"])}
            else:
                require(
                    all(plans[name][k] == v for k, v in report.items()), f"Different verdicts for {group}"
                )
            if name == "nominal":
                require(
                    data["paths"] == nominal["paths"] and signatures == nominal["signatures"],
                    "Prior mismatch",
                )
            receipts[group][name] = {
                "actual_calls": count,
                "events_sha256": sha256(canonical(logs)).hexdigest(),
            }
            if shop:
                start = shop.selects, shop.lookups
                live = capture(pair, trial, shop.lookup)
                require(live == (table, logs, count), "Local order history returned different events")
                queries[group][name] = shop.selects - start[0]
                require(queries[group][name] == shop.lookups - start[1], "Unexpected order SELECTs")
    return {"plans": plans, "receipts": receipts}, queries

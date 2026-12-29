"""Page-local source plans. All positions are zero-based. No renderer or fixture imports."""

from collections import defaultdict
from itertools import combinations, permutations, product
from math import factorial, prod

MODELS = ("permutation", "reuse")
PLANS = ("first", "group", "all")


def groups(values):
    """Group rows by exact minor units, within one currency and one page."""
    buckets = defaultdict(list)
    for index, value in enumerate(values):
        if type(value) is not int:
            raise ValueError("Expected integer minor units")
        buckets[value].append(index)
    return tuple(tuple(rows) for rows in buckets.values() if len(rows) > 1)


def count(blocks, model):
    """Non-identity maps, without allocating the maps themselves."""
    if model not in MODELS:
        raise ValueError("Unknown model")
    sizes = map(len, blocks)
    return prod(factorial(k) if model == "permutation" else k**k for k in sizes) - 1


def assignments(values, model, *, limit=4096):
    """Generate every non-identity source map, or fail before emitting a partial study."""
    blocks = groups(values)
    if count(blocks, model) > limit:
        raise ValueError("Too many maps to replay exhaustively")
    original = tuple(range(len(values)))
    choices = (
        permutations(group) if model == "permutation" else product(group, repeat=len(group))
        for group in blocks
    )
    for replacements in product(*choices):
        result = list(original)
        for block, sources in zip(blocks, replacements, strict=True):
            for dest, source in zip(block, sources, strict=True):
                result[dest] = source
        if tuple(result) != original:
            yield tuple(result)


def plans(blocks):
    """Three predetermined sets of destinations to monitor, independent of rendered evidence."""
    return {
        "first": blocks[0][:1] if blocks else (),
        "group": tuple(sorted(i for block in blocks for i in block[:-1])),
        "all": tuple(sorted(i for block in blocks for i in block)),
    }


def minimum(values, model, *, one_loss=False):
    """Minimum guaranteed detection set, or None if even all rows are insufficient."""
    blocks = groups(values)
    if model not in MODELS:
        raise ValueError("Unknown model")
    if not blocks:
        return ()
    if model == "reuse" and one_loss:
        return None
    return plans(blocks)["all" if one_loss or model == "reuse" else "group"]


def counterexample(values, selected, model, *, one_loss=False):
    """Find an invisible fault for this plan. Return (source map, lost row or None), or None."""
    if model not in MODELS:
        raise ValueError("Unknown model")
    selected = tuple(selected)
    if any(type(i) is not int or not 0 <= i < len(values) for i in selected):
        raise ValueError("Invalid destination")
    chosen = set(selected)
    for block in groups(values):
        # A transposition is the smallest permutation fault. Reuse needs just one destination.
        a, b = sorted(block, key=chosen.__contains__)[:2]
        moved = (a, b) if model == "permutation" else (a,)
        observed = chosen.intersection(moved)
        if len(observed) <= int(one_loss):
            result = list(range(len(values)))
            result[a] = b
            if model == "permutation":
                result[b] = a
            return tuple(result), next(iter(observed), None)
    return None


def allocate(pages, *, one_loss=False):
    """Maximize detected variants for every budget across independent page-local faults.

    Each page supplies a sequence of sets of *confirmed wrong destinations*, one per
    variant. A lost event can erase one such witness. Allocate rows once per page,
    applying the same set to every variant. No raw amounts or identities are needed.
    """
    best = [(0, ())]
    for faults in pages:
        faults = tuple(faults)
        slots = sorted(set().union(*faults))
        if len(slots) > 16:
            raise ValueError("Too many destinations for exact subset search")
        local = [
            max(
                (sum(len(changed.intersection(probe)) > int(one_loss) for changed in faults), probe)
                for probe in combinations(slots, budget)
            )
            for budget in range(len(slots) + 1)
        ]
        combined = [(-1, ())] * (len(best) + len(local) - 1)
        for spent, (previous, picks) in enumerate(best):
            for extra, (found, probe) in enumerate(local):
                if previous + found > combined[spent + extra][0]:
                    combined[spent + extra] = previous + found, (*picks, probe)
        best = combined
    return best


def frontier(pages, *, one_loss=False):
    """Publish scores only. Local allocations must stay in memory."""
    return [score for score, _ in allocate(pages, one_loss=one_loss)]

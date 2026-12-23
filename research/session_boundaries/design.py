"""Construct suites with equal adjacent coverage before consulting the handlers."""

from collections import Counter
from hashlib import sha256
from itertools import combinations, pairwise, product

CallPath = tuple[str, ...]
Suite = tuple[CallPath, ...]
MENU = tuple("".join(x) for x in product("AB", "12", "FD"))
EDGES = tuple(product(MENU, repeat=2))
LENGTHS = (7,) * 4 + (6,) * 6


def circuit(seed: int) -> CallPath:
    """An Euler circuit, omitting its repeated final vertex for easy rotation."""

    def outgoing(u):
        def key(v):
            return sha256(f"{seed}:{u}:{v}".encode("ascii")).digest()

        return sorted(MENU, key=key, reverse=True)

    left = {u: outgoing(u) for u in MENU}
    stack, finished = [MENU[0]], []
    while stack:
        edges = left[stack[-1]]
        if edges:
            stack.append(edges.pop())
        else:
            finished.append(stack.pop())
    tour = tuple(reversed(finished))
    if tour[0] != tour[-1] or Counter(pairwise(tour)) != Counter(EDGES):
        raise ValueError("Incomplete circuit")
    return tour[:-1]


def cut(tour: CallPath, offset: int) -> Suite:
    if len(tour) != len(EDGES) or not 0 <= offset < len(tour):
        raise ValueError("Expected a rotation of the 64-edge circuit")
    ring = tour + tour + tour[:1]
    paths = []
    for length in LENGTHS:
        paths.append(ring[offset : offset + length + 1])
        offset += length
    suite = tuple(paths)
    if transitions(suite) != Counter(EDGES):
        raise ValueError("Cuts changed the adjacent pairs")
    return suite


def transitions(suite: Suite):
    return Counter(edge for path in suite for edge in pairwise(path))


def mask(path: CallPath):
    return "".join(step[-1] for step in path)


def controls(suite: Suite):
    """All checked invariants. Positions and edges are counted within paths."""
    return (
        tuple(map(len, suite)),
        tuple(map(mask, suite)),
        Counter((i, step) for path in suite for i, step in enumerate(path)),
        Counter(path[-1] for path in suite),
        transitions(suite),
    )


def neighbours(suite: Suite):
    """Splice paths at a common interior vertex and deduplicate unordered suites."""
    seen = set()
    expected = controls(suite)
    for i, j in combinations(range(len(suite)), 2):
        a, b = suite[i], suite[j]
        if len(a) != len(b):
            continue
        for k in range(1, len(a) - 1):
            if a[k] != b[k] or a[:k] == b[:k] or a[k + 1 :] == b[k + 1 :]:
                continue
            if mask(a[k + 1 :]) != mask(b[k + 1 :]):
                continue
            paths = list(suite)
            paths[i], paths[j] = a[: k + 1] + b[k + 1 :], b[: k + 1] + a[k + 1 :]
            key = tuple(sorted(paths))
            if key in seen:
                continue
            seen.add(key)
            changed = tuple(paths)
            if controls(changed) != expected:
                raise ValueError("Unmatched swap")
            yield (i, j, k), changed


def designs():
    for seed in range(8):
        tour = circuit(seed)
        for offset in range(len(tour)):
            suite = cut(tour, offset)
            yield seed, offset, suite, tuple(neighbours(suite))

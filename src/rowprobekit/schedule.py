"""Choose short, ordered read histories using only request equality and deny flags."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from heapq import heapify, heappop, heapreplace

from .history_spec import MAX_CALLS, MAX_PATHS, MAX_PLAN_BYTES, schedule
from .spec import Obj, canonical, freeze, require

_Word = tuple[int, ...]


def _pattern(values: Iterable) -> _Word:
    """Equality classes in order of first appearance, e.g. P Q P R -> 0 1 0 2."""
    ranks = {}
    return tuple(ranks.setdefault(x, len(ranks)) for x in values)


def _geometry(steps: list[Obj]):
    rows = [{k: canonical(v) for k, v in step["request"].items()} for step in steps]
    fields = dict.fromkeys(k for row in rows for k in row)
    # None represents absence. A present JSON null is the byte string b"null".
    partitions = dict.fromkeys(_pattern(row.get(k) for row in rows) for k in fields)
    n = len(rows)
    columns = [p for p in partitions if len(set(p)) > 1]
    changes = {}
    directions = {}
    for i in range(n):
        for j in range(n):
            # Keep wide requests compact. Each class rank is < MAX_STEPS (32).
            mask = 0
            levels = bytearray()
            for k, column in enumerate(columns):
                if column[i] != column[j]:
                    mask |= 1 << k
                    levels.append(column[i])
                    levels.append(column[j])
            changes[i, j] = mask
            directions[i, j] = bytes(levels)
    return changes, directions


def _words(n: int, changes: dict, deny: list[bool]) -> Iterator[_Word]:
    """Pair motifs and a bounded number of nearby continuations per ordered pair."""
    for a in range(n):
        yield (a, a)
        yield (a, a, a)
        yield (a, a, a, a)
        for b in range(n):
            if a == b:
                continue
            yield from (
                (a, b),
                (a, a, b),
                (a, b, a),
                (a, b, b),
                (a, a, a, b),
                (a, a, b, a),
                (a, a, b, b),
                (a, b, a, b),
                (a, b, b, a),
            )
            # Permit/deny and same/new direction give at most four continuations.
            nearest = {}
            for c in range(n):
                if c in (a, b):
                    continue
                group = deny[c], changes[b, c] == changes[a, b]
                rank = changes[b, c].bit_count(), changes[a, c].bit_count(), c
                if group not in nearest or rank < nearest[group]:
                    nearest[group] = rank
            for _, _, c in nearest.values():
                yield from (
                    (a, b, c),
                    (a, a, b, c),
                    (a, b, b, c),
                    (a, b, c, a),
                    (a, b, c, b),
                    (b, a, b, c),
                )
                # A rectangle changes two disjoint field groups, undoing the first.
                if not changes[a, b] & changes[b, c]:
                    for d in range(n):
                        if changes[c, d] == changes[a, b] and changes[d, a] == changes[b, c]:
                            yield (a, b, c, d)
                            break


def _goals(steps: list[Obj], limit: int):
    n = len(steps)
    changes, directions = _geometry(steps)
    flags = [bool(step.get("deny")) for step in steps]
    # With only negative controls, reuse the ordinary diversity objective.
    deny = [False] * n if all(flags) else flags
    # Where a single change is impossible, use the shortest available contrast.
    widths = {}
    for (a, b), axes in changes.items():
        if axes:
            state = deny[a], deny[b]
            width = axes.bit_count()
            widths[state] = min(widths.get(state, width), width)
    close = {
        (a, b) for (a, b), axes in changes.items() if axes and axes.bit_count() == widths[deny[a], deny[b]]
    }
    goal_ids = {}
    weights = []

    def goal(points: int, *key) -> int:
        if key not in goal_ids:
            goal_ids[key] = len(weights)
            weights.append(points)
        return goal_ids[key]

    def features(word: _Word) -> Iterator[int]:
        for pos, (a, b) in enumerate(zip(word, word[1:], strict=False)):
            kind = a == b, deny[a], deny[b]
            axes = changes[a, b]
            direct = (a, b) in close and not (deny[a] and deny[b])
            negative = deny[a] and deny[b]
            yield goal(1 if deny[b] else 2, "target", b)
            yield goal(1 if negative else 3, "edge", a, b)
            yield goal(2 if negative else 12, "kind", kind)
            if direct:
                yield goal(10, "axis", kind, axes)
                yield goal(6, "levels", kind, axes, directions[a, b])
            elif axes:
                yield goal(2, "axis", kind, axes)
            if pos == 0:
                yield goal(1 if negative else 3, "initial", a, b)
                yield goal(3 if negative else 30, "initial-kind", kind)
                if direct:
                    yield goal(12, "initial-axis", kind, axes)

        for pos, (a, b, c) in enumerate(zip(word, word[1:], word[2:], strict=False)):
            motif = _pattern((a, b, c))
            statuses = deny[a], deny[b], deny[c]
            negative = all(statuses)
            core = not any(statuses) and motif in ((0, 0, 1), (0, 1, 0))
            yield goal(1 if negative else 2, "triple", a, b, c)
            yield goal(1 if negative else 12 if core else 6, "motif", motif, statuses)
            if pos == 0:
                yield goal(1 if negative else 26 if core else 3, "initial-motif", motif, statuses)
            if max(motif) == 1:
                edge = (a, b) if a != b else (b, c)
                if edge in close and not negative:
                    yield goal(16 if core else 6, "motif-axis", motif, statuses, changes[edge])
                    if core and pos == 0:
                        yield goal(8, "initial-motif-axis", motif, changes[edge])
        if len(word) == 4:
            motif = _pattern(word)
            statuses = tuple(deny[i] for i in word)
            yield goal(8, "shape", motif)
            yield goal(1 if all(statuses) else 2, "shape-status", motif, statuses)
            yield goal(1, "four", word)

    queues = {2: [], 3: [], 4: []}
    for word in _words(n, changes, deny):
        if len(word) > limit:
            continue
        ids = tuple(dict.fromkeys(features(word)))
        queues[len(word)].append((-sum(weights[i] for i in ids), word, ids))
    for queue in queues.values():
        heapify(queue)
    return queues, weights


def schedule_history(plan: Obj, *, budget: int) -> dict:
    """Replace the history schedule. Budget includes cold controls for one pass."""
    raw = freeze(plan)
    require(len(raw) <= MAX_PLAN_BYTES, "History plan exceeds 256 KiB")
    schedule(plan)
    result = json.loads(raw)
    steps = result["steps"]
    names = [step["id"] for step in steps]
    n = len(names)
    require(
        type(budget) is int and n <= budget <= MAX_CALLS,
        "Use an integer budget from the number of steps to 6144 calls per pass",
    )
    result.pop("depth", None)
    paths = result["paths"] = []
    room = MAX_PLAN_BYTES - len(canonical(result))
    if room < 0:  # "depth":1 is one byte shorter than "paths":[].
        del result["paths"]
        result["depth"] = 1
        return result
    left = budget - n
    if left < 2 or room < 1 + 2 * (min(map(len, names)) + 3):
        return result
    # Charge a separator per path and credit the first (absent) one in advance.
    room += 1
    queues, weights = _goals(steps, left)
    covered = set()
    chosen = {}
    while left >= 2 and n + len(chosen) < MAX_PATHS:
        options = []
        for cost, queue in queues.items():
            if cost > left:
                continue
            # Scores only fall. Re-score stale upper bounds until the top is exact.
            while queue:
                old, word, ids = queue[0]
                need = 2 + sum(len(names[i]) + 3 for i in word)
                if word in covered or need > room:
                    heappop(queue)
                    continue
                gain = sum(weights[i] for i in ids)
                if gain == -old:
                    # 12 is divisible by every cost. For a single request, keep
                    # the longest feasible run since it contains all shorter ones.
                    value = cost if n == 1 else gain * (12 // cost)
                    options.append((n == 1 or cost != left - 1, value, cost, need))
                    break
                heapreplace(queue, (-gain, word, ids))
        if not options:
            break
        _, _, cost, need = max(options)
        _, word, ids = heappop(queues[cost])
        chosen[word] = need
        left -= cost
        room -= need
        for i in ids:
            weights[i] = 0
        # An extension also executes its earlier cold prefix. Retire redundant
        # shorter paths only after the extension fits at full price.
        for k in range(2, cost):
            prefix = word[:k]
            covered.add(prefix)
            if prefix in chosen:
                room += chosen.pop(prefix)
                left += k
    paths.extend([names[i] for i in word] for word in chosen)
    return result

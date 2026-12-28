"""Measure an Oscar card, the single visibility gate and the two-session reference."""

import argparse
import json
import sqlite3
import sys
from collections import Counter
from contextlib import ExitStack, nullcontext
from functools import partial
from itertools import permutations
from pathlib import Path
from random import Random
from statistics import median
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[4]
METHODS = ("bare", "declared", "single", "paired")
MODES = ("normal", "wrong_display")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def load():
    """Load a trusted checkout into a fresh process. Never install or alter it."""
    root = ROOT
    sys.dont_write_bytecode = True
    sys.path[:0] = [str(root / "src"), str(root)]
    from integrations.oscar_visibility.selection.single import run as single
    from rowprobekit import django_visibility

    for module in (single, single.paired, single.card, django_visibility):
        require(Path(module.__file__).resolve().is_relative_to(root), "Unexpected checkout")
    return single


def schedule(rounds, seed=0):
    require(type(rounds) is int and rounds > 0, "Use a positive number of complete rounds")
    rng = Random(seed)
    for turn in range(rounds):
        orders = list(permutations(METHODS))
        rng.shuffle(orders)
        for i, order in enumerate(orders):
            # Even and odd permutations each balance the four positions.
            inversions = sum(a > b for j, a in enumerate(order) for b in order[j + 1 :])
            for mode in reversed(MODES) if (i + turn) % 2 else MODES:
                yield mode, order, bool((inversions + turn + MODES.index(mode)) % 2)


def bare_card(single, buyer, mode):
    """Same materialized Oscar page and same local template, without provenance checks."""
    orders = tuple(single.first_page(buyer))
    claim = orders[0].number
    body, _ = single.card.render(single.paired.MODES[mode], {"orders": orders})
    return claim, int(body)


def bare_session(single, shop, mode, gate, *, audit=False):
    price = single.paired.CASES["equal"]
    user, prior, later = shop.seed(price)
    first, writer, lookup = (single.Reads() for _ in range(3)) if audit else (None,) * 3
    with first.watch(shop.reader) if audit else nullcontext():
        old = tuple(single.first_page(user))
    require((old[0].number, int(single.card.pence(old[0]))) == prior, "Wrong priming order")
    shop.publish(later)
    with writer.watch(shop.writer) if audit else nullcontext():
        receipt = single.read_back(shop.writer, user)
    with lookup.watch(shop.reader) if audit else nullcontext():
        output = gate(bare_card, single, user, mode)
    require(output == receipt == (later.number, price), "Different bare declaration or amount")
    if audit:
        require(first.order_keys(user.pk) == (prior[0],), "Unexpected priming rows")
        require(lookup.order_keys(user.pk) == (later.number, prior[0]), "Unexpected bare page")
        require(lookup.counts == lookup.pages == 1, "Expected COUNT and one page query")
        return {"first": first.selects, "writer": writer.selects, "lookup": lookup.selects, "probe": 0}


class Clock:
    """Forward all work. Remove only fixture inserts and the controlled commit from active time."""

    def __init__(self, shop, profile):
        self.shop, self.profile = shop, profile
        self.reader, self.writer = shop.reader, shop.writer
        self.ns, self.calls = Counter(), Counter()
        self.inside = False

    def timed(self, name, fn, *args, **kwargs):
        start = perf_counter_ns()
        result = fn(*args, **kwargs)
        elapsed = perf_counter_ns() - start
        self.ns[name] += elapsed
        self.calls[name] += 1
        return result

    def seed(self, amount):
        return self.timed("excluded", self.shop.seed, amount)

    def publish(self, order):
        return self.timed("excluded", self.shop.publish, order)

    def gate(self, fn, *args, **kwargs):
        if self.profile:
            for name in ("lookup", "probe"):
                if name in kwargs:
                    kwargs[name] = partial(self.timed, name, kwargs[name])
        self.inside = True
        try:
            return self.timed("gate", fn, *args, **kwargs)
        finally:
            self.inside = False

    def stage(self, label, fn):
        def wrapped(*args, **kwargs):
            if self.inside:
                return self.timed(label, fn, *args, **kwargs)
            return fn(*args, **kwargs)

        return wrapped

    def install(self, stack, module, method):
        if method != "bare":
            wrapper = partial(self.gate, module.check_visibility)
            stack.enter_context(patch.object(module, "check_visibility", wrapper))
        if method in ("declared", "paired"):
            marker = partial(self.timed, "marker", module.mark_display)
            stack.enter_context(patch.object(module, "mark_display", marker))
        if self.profile:
            from django.template.base import Template

            for obj, attr, name in (
                (module, "first_page", "view"),
                (module.card, "render", "card"),
                (Template, "render", "render"),
            ):
                stack.enter_context(patch.object(obj, attr, self.stage(name, getattr(obj, attr))))

    def record(self, method, wall):
        sessions = 2 if method == "paired" else 1
        n = self.ns
        require(self.calls["gate"] == sessions, "Unexpected checker count")
        require(self.calls["excluded"] == 2 * sessions, "Expected seed and update per session")
        require(
            self.calls["marker"] == (sessions if method in ("declared", "paired") else 0),
            "Unexpected marker count",
        )
        active = wall - n["excluded"]
        require(active >= n["gate"] + n["marker"], "Overlapping timers")
        if not self.profile:
            return {"gate": n["gate"], "active": active, "marker": n["marker"]}
        require(all(self.calls[k] == sessions for k in ("view", "card", "render")), "Incomplete phases")
        require(self.calls["probe"] == (0 if method == "bare" else sessions), "Unexpected probe count")
        lookup = n["gate"] if method == "bare" else n["lookup"]
        phases = {
            "view": n["view"],
            "page_and_binding": lookup - n["view"] - n["card"],
            "template_setup": n["card"] - n["render"],
            "render": n["render"],
            "probe": n["probe"],
            "validation": n["gate"] - lookup - n["probe"],
        }
        require(min(phases.values()) >= 0 and sum(phases.values()) == n["gate"], "Phase overlap")
        return phases


def trial(single, shop, mode, method, profile):
    """Time the actual checker functions. Run the benchmark assertions after the clocks stop."""
    clock = Clock(shop, profile)
    module = single.paired if method in ("declared", "paired") else single
    with ExitStack() as stack:
        clock.install(stack, module, method)
        start = perf_counter_ns()
        if method == "bare":
            bare_session(single, clock, mode, clock.gate)
        elif method == "declared":
            common, claim, _, costs = module.session(clock, "equal", mode, observe=False)
            result = {**common, "declared": claim}
        elif method == "single":
            result, costs = single.one(clock, "equal", mode)
        else:
            result, a, b = module.pair(clock, "equal", mode)
        wall = perf_counter_ns() - start

    if method != "bare":
        selected = "selected" if method == "single" else "observed"
        require(result["declared"]["verdict"] == "pass", "Declaration changed")
        expected = "pass" if mode == "normal" else "fail"
        if method != "declared":
            require(result[selected]["verdict"] == expected, "Unexpected selected source")
        require(result["reply"] == "match" and result["fetched_rows"] == 2, "Different rendered page")
        if method == "single":
            require(result["verdict"] == expected and result["lookups"] == 1, "Single result changed")
        else:
            require(result["displayed"] == ("latest" if mode == "normal" else "older"), "Wrong marker")
            if method == "paired":
                require(result["paired"] == expected and a == b, "Reference result changed")
                costs = {k: a[k] + b[k] for k in a}
        counts = {key: costs[key] for key in ("first", "writer", "lookup", "probe")}
    else:
        counts = None
    return clock.record(method, wall), counts


def counts_for(single, shop):
    """Untimed audit and warm-up. Every method runs in both timing configurations."""
    reference = {}
    for mode in MODES:
        bare = bare_session(single, shop, mode, lambda fn, *args: fn(*args), audit=True)
        for profile in (False, True):
            for method in METHODS:
                _, counts = trial(single, shop, mode, method, profile)
                counts = bare if method == "bare" else counts
                require(reference.setdefault(method, counts) == counts, "Different query budgets")
    require(reference["single"] == {**reference["bare"], "probe": 1}, "Extra work beyond one probe")
    require(reference["declared"] == reference["single"], "Declaration uses a different query plan")
    require(reference["paired"] == {k: 2 * v for k, v in reference["single"].items()}, "Unmatched replay")
    return reference


def to_us(value):
    return round(value / 1000, 1)


def differences(samples, high, low):
    delta = [r["plain"][high]["gate"] - r["plain"][low]["gate"] for r in samples]
    return {
        "median_us": to_us(median(delta)),
        "min_us": to_us(min(delta)),
        "max_us": to_us(max(delta)),
        "positive": sum(d > 0 for d in delta),
    }


def summarize(samples):
    summary = {}
    for mode in MODES:
        group = [r for r in samples if r["mode"] == mode]
        require(group, "Missing card control")
        per_method = {}
        for method in METHODS:
            per_method[method] = {
                part: {
                    field: to_us(median(r[part][method][field] for r in group))
                    for field in group[0][part][method]
                }
                for part in ("plain", "profile")
            }
        summary[mode] = {
            "blocks": len(group),
            "median_us": per_method,
            "single_minus_declared": differences(group, "single", "declared"),
            "single_minus_bare": differences(group, "single", "bare"),
            "paired_minus_single": differences(group, "paired", "single"),
        }
    return summary


def measure(single, shop, rounds, seed):
    budgets = counts_for(single, shop)
    samples = []
    for mode, order, profile_first in schedule(rounds, seed):
        record = {"mode": mode, "order": list(order), "profile_first": profile_first}
        for profile in (profile_first, not profile_first):
            part = {}
            for method in order:
                values, counts = trial(single, shop, mode, method, profile)
                if method != "bare":
                    require(counts == budgets[method], "Query budgets changed during timing")
                part[method] = values
            record["profile" if profile else "plain"] = part
        samples.append(record)
    for mode in MODES:
        bare = bare_session(single, shop, mode, lambda fn, *args: fn(*args), audit=True)
        require(bare == budgets["bare"], "Unstable bare read audit")
    return {
        "format": "rowprobekit/oscar-card-cost-v1",
        "django": single.DJANGO,
        "django_oscar": single.OSCAR,
        "python": ".".join(map(str, sys.version_info[:3])),
        "sqlite": sqlite3.sqlite_version,
        "rounds": rounds,
        "seed": seed,
        "selects": budgets,
        "summary": summarize(samples),
        "samples_ns": samples,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--seed", type=int, default=0, help="order randomization seed")
    parser.add_argument("--rounds", type=int, default=2, help="sets of 24 balanced method orders per mode")
    output = parser.add_mutually_exclusive_group()
    output.add_argument(
        "--check", action="store_true", help="check controls and phases without timing thresholds"
    )
    output.add_argument("--json", action="store_true", help="include per-block nanosecond samples")
    args = parser.parse_args()
    if args.rounds < 1:
        parser.error("Use at least one round")
    single = load()
    with single.open_store() as shop:
        if args.check:
            result = {"selects": counts_for(single, shop)}
        else:
            result = measure(single, shop, args.rounds, args.seed)
            if not args.json:
                del result["samples_ns"]
    print(json.dumps(result, indent=None if args.json else 2))


if __name__ == "__main__":
    main()

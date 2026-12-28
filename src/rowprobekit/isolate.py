"""Replay a bounded subsequence search on a trusted, resettable application.

Only actions before the first confirmed discrepancy may be removed. The
affected step and the order of remaining calls stay fixed. Raw comparisons
are transient. No production traffic or inference from a public report.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from itertools import combinations

from .history import Factory, HistoryTrial, _identifiers
from .history_report import _uncertain, cell_status
from .history_spec import PathIds
from .spec import InputError, Obj, canonical, require, valid_id


def _choose_path(trial: HistoryTrial, path: PathIds | list[str]) -> PathIds:
    require(
        type(path) in (list, tuple) and 2 <= len(path) <= 8 and all(valid_id(x) for x in path),
        "Choose a named sequence of two to eight steps",
    )
    selected = tuple(path)
    require(selected in trial.paths, "The selected sequence is outside this plan")
    return selected


def _project(trial: HistoryTrial, paths: tuple[PathIds, ...]) -> HistoryTrial:
    aliases = {alias for path in paths for alias in path}
    plan = trial.plan
    plan.pop("depth", None)
    plan["steps"] = [step for step in plan["steps"] if step["id"] in aliases]
    plan["paths"] = [list(path) for path in paths if len(path) > 1]
    return HistoryTrial(plan)


@dataclass(frozen=True)
class Reproduction:
    """Original gate, optional independent confirmation and public search metadata.

    'tested' counts unique subsequences ending at the same step, including the
    singleton and original prefix. 'calls' counts actual invocations of both
    builds across all phases, or None if a replay was interrupted. 'unresolved' counts shorter uncertain sequences.
    """

    report: Obj
    path: PathIds
    prefix: PathIds
    reason: str
    tested: int
    unresolved: int
    calls: int | None
    sequence: PathIds = ()
    replay: Obj | None = None

    def focused_trial(self, original: HistoryTrial) -> HistoryTrial:
        """Recreate the private test from its owner's original plan."""
        require(original.digest == self.report["plan_sha256"], "Original plan required")
        require(self.replay is not None and self.sequence, "No confirmed reproduction")
        focused = _project(original, (self.sequence,))
        require(focused.digest == self.replay["plan_sha256"], "Focused plan mismatch")
        return focused


def _endings(prefix: PathIds) -> tuple[PathIds, ...]:
    # At most 128 position subsets for a length-eight input. Duplicates from
    # repeated actions are collapsed, preserving shortest-first enumeration.
    return tuple(
        dict.fromkeys(
            part + prefix[-1:] for size in range(len(prefix)) for part in combinations(prefix[:-1], size)
        )
    )


def _value(result: Obj, trace: bool) -> bytes:
    content = {k: v for k, v in result.items() if k != "sources"}
    if trace and "sources" in result:
        content["sources"] = sorted(result["sources"])
    return canonical(content)


class _Search:
    def __init__(
        self, trial: HistoryTrial, path: PathIds | list[str], before: str, after: str, outputs_only: bool
    ):
        _identifiers(before, after, outputs_only)
        self.path = _choose_path(trial, path)
        self.original = trial
        self.active: HistoryTrial | None = trial
        self.before, self.after = before, after
        self.outputs_only = outputs_only
        self.prefix = ()
        self.selected = ()
        self.calls = 0
        self.unresolved = 0
        self.endings = ()
        self.tested = 0
        self.target = None
        self.outcome = None

    def finish(self, reason: str, replay: Obj | None = None):
        self.outcome = Reproduction(
            self.report,
            self.path,
            self.prefix,
            reason,
            self.tested,
            self.unresolved,
            self.calls,
            self.selected if replay else (),
            replay,
        )
        self.active = None

    def project(self, paths: tuple[PathIds, ...]):
        # An original near 256 KiB can fit while its expanded schedule does not.
        try:
            self.active = _project(self.original, paths)
        except InputError:
            self.finish("limit")

    @contextmanager
    def phase(self):
        initial = self.active is self.original
        try:
            yield
        except InputError:
            if initial:
                raise
            self.calls = None
            self.finish("interrupted")

    def _signature(self, item: Obj, events: dict, sequence: PathIds):
        """A clean lead-in, clean reference and two identical replies at this endpoint."""
        n = len(sequence)
        if any(cell_status(c) != "pass" for row in item["before"] for c in row[:n]):
            return None
        if any(_uncertain(c) for row in item["after"] for c in row[:n]):
            return None
        for i in range(n):
            first, second = (row[i] for row in item["after"])
            if first != second:
                return None
            if i < n - 1 and cell_status(first) != "pass":
                return False
        if cell_status(item["after"][0][n - 1]) != "fail":
            return False
        results = [events[tuple(item["path"]), attempt][n - 1] for attempt in (1, 2)]
        a, b = (_value(r, self.trace) for r in results)
        if a != b:
            return None
        return a

    def consume(self, old: Obj, new: Obj):
        active = self.active
        report = active.assess(old, new, outputs_only=self.outputs_only)
        self.calls += sum(report["summary"][side]["calls"] for side in ("before", "after"))
        events = {(tuple(r["path"]), r["attempt"]): r["results"] for r in new["runs"]}
        paths = {tuple(item["path"]): item for item in report["paths"]}
        if active is self.original:
            self.report = report
            item = paths[self.path]
            failures = [i for row in item["after"] for i, c in enumerate(row) if cell_status(c) == "fail"]
            if not failures:
                self.finish("no_failure" if item["gate"] == "pass" else "incomplete")
                return
            self.prefix = self.path[: min(failures) + 1]
            self.trace = not self.outputs_only and any(
                s["trace"] and s["id"] == self.prefix[-1] for s in report["steps"]
            )
            self.target = self._signature(item, events, self.prefix)
            if not self.target:
                self.finish("incomplete")
                return
            self.endings = _endings(self.prefix)
            self.project(self.endings)
        elif not self.selected:
            self.tested = len(self.endings)
            # A shorter failure has no value if the original prefix no longer reproduces.
            if self._signature(paths[self.prefix], events, self.prefix) != self.target:
                self.finish("changed")
                return
            gaps = []
            for sequence in self.endings:
                signature = self._signature(paths[sequence], events, sequence)
                if signature == self.target:
                    self.selected = sequence
                    break
                if signature is None:
                    gaps.append(len(sequence))
            self.unresolved = sum(n < len(self.selected) for n in gaps)
            self.project((self.selected,))
        else:
            if self._signature(paths[self.selected], events, self.selected) != self.target:
                self.finish("changed")
                return
            self.finish("confirmed", report)


def isolate_history(
    trial: HistoryTrial,
    path: PathIds | list[str],
    reference: Factory,
    candidate: Factory,
    *,
    before: str = "reference",
    after: str = "candidate",
    outputs_only: bool = False,
) -> Reproduction:
    """Run the plan, search subsequences and recheck the first stable match independently."""
    search = _Search(trial, path, before, after, outputs_only)
    while active := search.active:
        with search.phase():
            search.consume(active.capture(before, reference), active.capture(after, candidate))
    return search.outcome


async def isolate_history_async(
    trial: HistoryTrial,
    path: PathIds | list[str],
    reference: Factory,
    candidate: Factory,
    *,
    before: str = "reference",
    after: str = "candidate",
    outputs_only: bool = False,
) -> Reproduction:
    """Async variant with serialized calls and an independent lifecycle for every path."""
    search = _Search(trial, path, before, after, outputs_only)
    while active := search.active:
        with search.phase():
            search.consume(
                await active.capture_async(before, reference), await active.capture_async(after, candidate)
            )
    return search.outcome

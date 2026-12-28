"""Search all order-preserving deletions before a fixed history failure.

The application must supply resettable, read-only factories. Comparisons of
actual replies and source sets stay in memory. Only public aliases, verdicts
and the original redacted report survive the search.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass

from .history import Factory, HistoryTrial, _identifiers
from .history_report import _uncertain, cell_status
from .history_spec import PathIds
from .isolate import _choose_path, _endings, _project, _value
from .spec import InputError, Obj, require


@dataclass(frozen=True)
class SequenceResult:
    """One distinct alias sequence. Several position subsets can spell it."""

    path: PathIds
    outcome: str
    reason: str | None = None


def _inside(shorter: PathIds, longer: PathIds) -> bool:
    """Strict subsequence, with the common final occurrence already fixed."""
    remaining = iter(longer[:-1])
    return len(shorter) < len(longer) and all(alias in remaining for alias in shorter[:-1])


@dataclass(frozen=True)
class TriggerSets:
    """Redacted observations for a single selected path.

    Only proven minima are returned. An unresolved *proper* subsequence
    blocks a minimality claim. An unresolved shorter sequence anywhere
    blocks a shortest claim. Required alias counts need a complete search.
    """

    report: Obj
    path: PathIds
    prefix: PathIds
    reason: str
    tested: int
    calls: int | None
    sequences: tuple[SequenceResult, ...]

    @property
    def total(self) -> int:
        return len(self.sequences)

    @property
    def unknown(self) -> int:
        return sum(row.outcome == "unknown" for row in self.sequences)

    @property
    def complete(self) -> bool:
        return self.reason == "complete"

    @property
    def same(self) -> tuple[PathIds, ...]:
        return tuple(row.path for row in self.sequences if row.outcome == "same")

    @property
    def minimal(self) -> tuple[PathIds, ...]:
        blockers = [r.path for r in self.sequences if r.outcome in ("same", "unknown")]
        return tuple(p for p in self.same if not any(_inside(q, p) for q in blockers))

    @property
    def shortest(self) -> tuple[PathIds, ...]:
        possible = [len(r.path) for r in self.sequences if r.outcome in ("same", "unknown")]
        length = min(possible, default=0)
        return tuple(p for p in self.same if len(p) == length)

    @property
    def required(self) -> PathIds | None:
        """Multiset of preceding aliases common to every match. Order is immaterial."""
        if not self.complete:
            return None
        first, *others = self.same
        counts = Counter(first[:-1])
        for path in others:
            counts &= Counter(path[:-1])
        return tuple(counts.elements())

    @property
    def controls(self) -> list[Obj]:
        """One-step edits from every match. Positions are 1-based in the longer path."""
        edges = defaultdict(dict)
        for row in self.sequences:
            longer = row.path
            for i in range(len(longer) - 1):
                shorter = longer[:i] + longer[i + 1 :]
                edges[longer].setdefault(shorter, []).append(i + 1)
                edges[shorter].setdefault(longer, []).append(i + 1)
        outcomes = {r.path: r.outcome for r in self.sequences}
        return [
            {
                "from": list(path),
                "to": list(other),
                "edit": "drop" if len(path) > len(other) else "add",
                "positions": positions,
                "outcome": outcomes[other],
            }
            for path in self.same
            for other, positions in edges[path].items()
        ]

    def focused_trial(self, original: HistoryTrial, sequence: PathIds | list[str]) -> HistoryTrial:
        """Recover a private test for any confirmed match from the original plan."""
        require(original.digest == self.report["plan_sha256"], "Original plan required")
        require(
            type(sequence) in (list, tuple) and tuple(sequence) in self.same, "Choose a confirmed match"
        )
        return _project(original, (tuple(sequence),))

    def minimal_trial(self, original: HistoryTrial) -> HistoryTrial:
        """Build a focused diagnostic containing every proven minimum and its cold controls.

        Use regression_trial() for a gate that also retains the original plan.
        Use focused_trial() to inspect a confirmed match from a partial search.
        """
        require(original.digest == self.report["plan_sha256"], "Original plan required")
        require(self.complete and bool(self.minimal), "A complete set of reproductions is required")
        return _project(original, self.minimal)

    def regression_trial(self, original: HistoryTrial) -> HistoryTrial:
        """Keep the original gate, then append missing minima after a complete search.

        A shorter reproducer can miss a different regression. Preserve the entire
        original schedule in order, including unrelated paths and cold controls.
        Return the same trial if the evidence is partial or nothing needs adding.
        The normal plan limits still apply. Never trim old coverage to make room.
        """
        require(original.digest == self.report["plan_sha256"], "Original plan required")
        if not self.complete:
            return original
        present = set(original.paths)
        extra = tuple(path for path in self.minimal if path not in present)
        return _project(original, original.paths + extra) if extra else original

    def to_dict(self) -> Obj:
        """JSON-ready public summary. The unchanged full gate is available as report."""
        return {
            "format": "rowprobekit/trigger-sets-v1",
            **{k: self.report[k] for k in ("plan_sha256", "before", "after", "verdict", "outputs_only")},
            "path": list(self.path),
            "prefix": list(self.prefix),
            "reason": self.reason,
            "complete": self.complete,
            "tested": self.tested,
            "total": self.total,
            "unknown": self.unknown,
            "calls": self.calls,
            "minimal": list(map(list, self.minimal)),
            "shortest": list(map(list, self.shortest)),
            "required": None if self.required is None else list(self.required),
            "sequences": [
                {
                    "path": list(r.path),
                    "outcome": r.outcome,
                    **({"reason": r.reason} if r.reason else {}),
                }
                for r in self.sequences
            ],
            "controls": self.controls,
        }


@dataclass(frozen=True)
class _Observation:
    # Transient only. Different raw errors can have identical redacted cells.
    status: str
    values: tuple[bytes, ...] = ()
    gap: str | None = None


class _Batch:
    def __init__(self, report: Obj, candidate: Obj):
        self.items = {tuple(item["path"]): item for item in report["paths"]}
        self.events = {(tuple(r["path"]), r["attempt"]): r["results"] for r in candidate["runs"]}
        self.traced = {s["id"] for s in report["steps"] if s["trace"] and not report["outputs_only"]}

    def prefixes(self, selected: tuple[PathIds, ...]) -> dict[PathIds, _Observation]:
        """Reconcile every occurrence of a selected history from a fresh session.

        A run of A C D also observes A C, regardless of the later D. A B C
        does not observe A C. Never project away intervening calls here.
        """
        wanted = set(selected)
        seen: dict[PathIds, _Observation] = {}
        for path in self.items:
            for n in range(1, len(path) + 1):
                prefix = path[:n]
                if prefix not in wanted:
                    continue
                current = self._observe(path, n)
                if seen.setdefault(prefix, current) != current:
                    seen[prefix] = _Observation("unknown", gap="unstable")
        return seen

    def _observe(self, path: PathIds, n: int) -> _Observation:
        """Compare both passes, including the actual value of any earlier failure."""
        item = self.items[path]
        if any(cell_status(c) != "pass" for row in item["before"] for c in row[:n]):
            return _Observation("unknown", gap="reference")
        for row in item["after"]:
            for cell in row[:n]:
                if _uncertain(cell):
                    gap = "missing_source" if cell["origin"] == "missing" else "unavailable"
                    return _Observation("unknown", gap=gap)
        first, second = (
            tuple(_value(event, path[i] in self.traced) for i, event in enumerate(self.events[path, a][:n]))
            for a in (1, 2)
        )
        if first != second:
            return _Observation("unknown", gap="unstable")
        failed = [i for i, cell in enumerate(item["after"][0][:n]) if cell_status(cell) == "fail"]
        if not failed:
            return _Observation("pass")
        if failed[0] != n - 1:
            return _Observation("earlier", first)
        return _Observation("fail", first[-1:])


class _Search:
    def __init__(self, trial, path, before, after, outputs_only, max_sequences):
        _identifiers(before, after, outputs_only)
        require(type(max_sequences) is int and 1 <= max_sequences <= 128, "Select 1 to 128 sequences")
        self.path = _choose_path(trial, path)
        self.original = trial
        self.active: HistoryTrial | None = trial
        self.outputs_only = outputs_only
        self.budget = max_sequences
        self.prefix = ()
        self.endings = ()
        self.tested = 0
        self.calls = 0
        self.observed = {}
        self.results = {}

    def finish(self, reason: str):
        self.active = None
        self.outcome = TriggerSets(
            self.report,
            self.path,
            self.prefix,
            reason,
            self.tested,
            self.calls,
            tuple(self.results.get(p, SequenceResult(p, "unknown", reason)) for p in self.endings),
        )

    def start(self, batch: _Batch):
        item = batch.items[self.path]
        failures = [i for row in item["after"] for i, c in enumerate(row) if cell_status(c) == "fail"]
        anchor = self.path[: min(failures) + 1] if failures else self.path
        self.target = batch.prefixes((anchor,))[anchor]
        if not failures:
            self.finish("no_failure" if self.target.status == "pass" else "incomplete")
            return
        self.prefix = anchor
        if self.target.status != "fail":
            self.finish("incomplete")
            return
        self.endings = _endings(self.prefix)
        # The endpoint cold control and the unchanged prefix are both mandatory.
        if self.budget == 1 and len(self.endings) > 1:
            self.finish("budget")
            return
        self.selected = (
            self.endings[: self.budget - 1] + (self.prefix,)
            if self.budget < len(self.endings)
            else self.endings
        )
        self.initial = batch.prefixes(self.selected)
        try:
            self.active = _project(self.original, self.selected)
        except InputError:
            self.finish("limit")

    def consume(self, old: Obj, new: Obj):
        report = self.active.assess(old, new, outputs_only=self.outputs_only)
        self.calls += sum(report["summary"][side]["calls"] for side in ("before", "after"))
        batch = _Batch(report, new)
        if self.active is self.original:
            self.report = report
            self.start(batch)
            return
        self.tested = len(self.selected)
        current = batch.prefixes(self.selected)
        if current[self.prefix] != self.target:
            self.finish("changed")
            return
        if not self.observed:
            self.observed = current
            return
        for path, actual in current.items():
            if actual != self.observed[path] or actual != self.initial.get(path, actual):
                result = SequenceResult(path, "unknown", "unstable")
            elif actual.status == "fail":
                result = SequenceResult(path, "same" if actual == self.target else "different")
            else:
                result = SequenceResult(path, actual.status, actual.gap)
            self.results[path] = result
        if self.tested < len(self.endings):
            for path in self.endings:
                self.results.setdefault(path, SequenceResult(path, "unknown", "budget"))
            self.finish("budget")
        elif any(r.outcome == "unknown" for r in self.results.values()):
            self.finish("incomplete")
        else:
            self.finish("complete")


def trigger_sets(
    trial: HistoryTrial,
    path: PathIds | list[str],
    reference: Factory,
    candidate: Factory,
    *,
    before: str = "reference",
    after: str = "candidate",
    outputs_only: bool = False,
    max_sequences: int = 128,
) -> TriggerSets:
    """Find all inclusion-minimal reproductions of the first stable discrepancy.

    Always run the original plan. A budget limits distinct endpoint sequences
    in each of two additional sweeps, not handler calls. Both sweeps include
    cold controls and two passes per build on fresh application instances.
    """
    search = _Search(trial, path, before, after, outputs_only, max_sequences)
    while active := search.active:
        try:
            search.consume(active.capture(before, reference), active.capture(after, candidate))
        except InputError:
            if active is trial:
                raise
            search.calls = None
            search.finish("interrupted")
    return search.outcome


async def trigger_sets_async(
    trial: HistoryTrial,
    path: PathIds | list[str],
    reference: Factory,
    candidate: Factory,
    *,
    before: str = "reference",
    after: str = "candidate",
    outputs_only: bool = False,
    max_sequences: int = 128,
) -> TriggerSets:
    """Serialized async variant. Cancellation propagates through the history lifecycle."""
    search = _Search(trial, path, before, after, outputs_only, max_sequences)
    while active := search.active:
        try:
            search.consume(
                await active.capture_async(before, reference), await active.capture_async(after, candidate)
            )
        except InputError:
            if active is trial:
                raise
            search.calls = None
            search.finish("interrupted")
    return search.outcome

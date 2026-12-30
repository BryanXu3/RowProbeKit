"""Committed edits to disposable SQLite rows. Expected snapshots come from the input alone."""

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass, replace
from types import SimpleNamespace

from django.db import connection, transaction
from django.db.models import F

from ..protocol import Invoice, require
from .service import Entry, LedgerClock, store

STRATEGIES = ("cutoff", "grant", "ledger", "both", "row", "version", "direct")
SIGNALS = ("advanced", "held")
CHANGES = ("append", "backfill", "correct", "restore", "cancel", "empty", "narrow", "repeat")


@dataclass(frozen=True)
class Trial:
    change: str
    earlier: Invoice
    later: Invoice
    visible: tuple[str, ...]

    @property
    def warm(self):
        return self.earlier if self.change == "append" else self.later

    @property
    def expected(self):
        if self.change == "empty":
            return None
        if self.change in ("cancel", "narrow"):
            return self.earlier
        return replace(self.later, pence=self.later.pence + int(self.change == "correct"))

    @property
    def version(self):
        return {"correct": 2, "restore": 3}.get(self.change, 1)

    @property
    def equal_pair(self):
        return self.change == "append" and self.earlier.pence == self.later.pence

    def user(self, *, probe=False, advanced=False):
        narrow = probe and self.change == "narrow"
        return SimpleNamespace(
            buyer=self.later.buyer,
            through=self.earlier.minute if narrow else self.later.minute,
            revision=2 if narrow and advanced else 1,
            is_authenticated=True,
            granted=True,
        )


def plan(invoices):
    histories = defaultdict(list)
    for entry in invoices:
        histories[entry.buyer].append(entry)
    require(len({entry.order for entry in invoices}) == len(invoices), "Duplicate order alias")
    jobs = {event: [] for event in CHANGES}
    for buyer in sorted(histories):
        rows = sorted(histories[buyer], key=lambda row: row.minute)
        require(len({row.minute for row in rows}) == len(rows) >= 2, "Need distinct ordered pairs")
        newest = tuple(row.order for row in reversed(rows))
        for i, row in enumerate(rows[1:], 1):
            jobs["append"].append(Trial("append", rows[i - 1], row, newest[-(i + 1) :]))
        for change in CHANGES[1:]:
            if change == "empty":
                # Only the earliest entry is inside this particular grant.
                trial = Trial(change, rows[0], rows[0], ())
            else:
                visible = newest[1:] if change in ("cancel", "narrow") else newest
                trial = Trial(change, rows[-2], rows[-1], visible)
            jobs[change].append(trial)
    return jobs


def seed(invoices):
    require(connection.settings_dict["NAME"] == ":memory:", "Expected a private in-memory database")
    with connection.schema_editor() as schema:
        schema.create_model(Entry)
        schema.create_model(LedgerClock)
    Entry.objects.bulk_create([Entry(**vars(row)) for row in invoices])
    LedgerClock.objects.bulk_create([LedgerClock(buyer=b) for b in sorted({r.buyer for r in invoices})])


def check_reset(invoices):
    rows = Entry.objects.values_list("order", "buyer", "minute", "pence", "version", "cancelled")
    expected = [(r.order, r.buyer, r.minute, r.pence, 1, False) for r in invoices]
    require(sorted(rows) == sorted(expected), "Ledger not restored")
    clocks = dict(LedgerClock.objects.values_list("buyer", "revision"))
    require(clocks == {r.buyer: 1 for r in invoices}, "Clock not restored")


def insert(trial):
    if trial.change == "append":
        return trial.later
    if trial.change == "backfill":
        return trial.earlier
    return None


def change_ledger(trial, advanced):
    """Call after the warm GET. Each write commits before any next step."""
    require(connection.get_autocommit(), "Interventions must run outside an enclosing transaction")
    if trial.change == "narrow":
        return
    row = insert(trial)
    for step in range(2 if trial.change == "restore" else 1):
        with transaction.atomic():
            if row:
                Entry.objects.create(**vars(row))
            elif trial.change != "repeat":
                updates = (
                    {"cancelled": True}
                    if trial.change in ("cancel", "empty")
                    else {"pence": F("pence") + (1 if step == 0 else -1)}
                )
                changed = Entry.objects.filter(pk=trial.later.order).update(
                    version=F("version") + 1, **updates
                )
                require(changed == 1, "Unmatched mutation")
            if advanced:
                affected = LedgerClock.objects.filter(pk=trial.later.buyer).update(
                    revision=F("revision") + 1
                )
                require(affected == 1, "Unmatched buyer clock")


@contextmanager
def prepared(trial):
    store.clear()
    row = insert(trial)
    if row:
        count, _ = Entry.objects.filter(pk=row.order).delete()
        require(count == 1, "Could not stage a late insert")
    try:
        yield
    finally:
        store.clear()
        if row and not Entry.objects.filter(pk=row.order).exists():
            Entry.objects.create(**vars(row))
        if trial.change in ("correct", "restore", "cancel", "empty"):
            Entry.objects.filter(pk=trial.later.order).update(
                version=1, pence=trial.later.pence, cancelled=False
            )
        LedgerClock.objects.filter(pk=trial.later.buyer).update(revision=1)

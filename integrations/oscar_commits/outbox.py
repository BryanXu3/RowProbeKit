"""Recover a missing invalidation from the same in-memory transaction as the new order."""

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from threading import get_ident

from rowprobekit import canonical, load

from ..oscar_freshness.service import ROOT as CLOCK
from ..oscar_freshness.service import windows
from ..oscar_orders.business import ensure, freeze_check
from ..oscar_orders.study import write_new
from .database import open_ledger
from .slots import OrderCache

ROOT = Path(__file__).parent
CASES = ("commit", "retry", "rollback")


class _Outbox:
    """One consumer. A read leaves the row available until explicit acknowledgement."""

    def __init__(self):
        from django.db import connection

        self.db = connection
        self.sql = Counter()
        with self.db.cursor() as cursor:
            cursor.execute(
                "CREATE TABLE pending_notice (event INTEGER PRIMARY KEY AUTOINCREMENT, buyer INTEGER NOT NULL)"
            )

    def count_sql(self, execute, sql, params, many, context):
        result = execute(sql, params, many, context)
        if "pending_notice" in sql:
            self.sql[sql.split()[0].lower() + "s"] += 1
        return result

    def stage(self, buyer):
        ensure(self.db.in_atomic_block, "Notice must share the order transaction")
        with self.db.cursor() as cursor:
            cursor.execute("INSERT INTO pending_notice (buyer) VALUES (%s)", [buyer])

    def poll(self):
        ensure(not self.db.in_atomic_block, "Read notices only after the order transaction")
        with self.db.cursor() as cursor:
            cursor.execute("SELECT event, buyer FROM pending_notice ORDER BY event LIMIT 1")
            return cursor.fetchone()

    def ack(self, event):
        with self.db.cursor() as cursor:
            cursor.execute("DELETE FROM pending_notice WHERE event = %s AND buyer = %s", event)
            ensure(cursor.rowcount == 1, "Notice was already acknowledged")


def _score(actual, expected):
    stale = actual[0] != expected[0]
    changed = actual[1] != expected[1]
    return {"stale": int(stale), "changed": int(changed), "hidden": int(stale and not changed)}


def _observe(pool, ledger, box, case, index, item, totals, phases):
    cache = OrderCache()
    prior = (f"h{index:04d}-prev", item[1])
    latest = (f"h{index:04d}-last", item[2])
    rollback = case == "rollback"
    target = prior if rollback else latest
    reads, deliveries = [], []

    def read(*, direct=False):
        fetch = partial(ledger.latest, index)
        job = pool.submit(fetch) if direct else pool.submit(cache.read, index, fetch)
        invoice = job.result(timeout=30)
        ensure(invoice in (prior, latest), "Wrong order identity or amount")
        reads.append(list(invoice))
        return invoice

    def committed():
        totals["callbacks"] += 1  # Intentionally do not notify the cache.

    def deliver(event):
        ensure(event[1] == index, "Notice addressed to a different account")
        cache.invalidate(event[1])
        deliveries.append(list(event))

    ensure(read() == prior, "Initial cache fill did not see the prior invoice")
    ledger.place(index, committed, rollback=rollback, stage=partial(box.stage, index))
    ensure(read(direct=True) == target, "Independent order lookup disagreed with the fixture")
    phases["before"].update(_score(read(), target))
    event = box.poll()
    ensure((event is None) == rollback, "The notice and order did not commit together")
    if event is not None:
        totals["event_count"] += 1
        deliver(event)
        if case == "retry":
            # Stop before DELETE, allow a new cache fill, then poll the table again.
            phases["interrupted"].update(_score(read(), target))
            repeated = box.poll()
            ensure(repeated == event, "Expected the same unacknowledged notice")
            deliver(repeated)
        box.ack(event)
        totals["acks"] += 1
    phases["after"].update(_score(read(), target))
    if event is not None:
        totals["pending"] += int(box.poll() is not None)
    totals.update(windows=1, reads=len(reads), deliveries=len(deliveries))
    return canonical([case, index, reads, deliveries])


def check_rows(result, entries):
    """Check observed costs and outcomes against the independent schedule in OUTBOX.md."""
    n = len(entries)
    equal = sum(old == new for _, old, new in entries)
    ensure((result["windows"], result["equal"]) == (n, equal), "Unexpected window population")
    ensure((result["initial"], result["final"]) == (3 * n, 5 * n), "Wrong committed order count")
    ensure(set(result["cases"]) == set(CASES), "Missing outbox condition")
    clean = {"stale": 0, "changed": 0, "hidden": 0}
    for case, row in result["cases"].items():
        committed = 0 if case == "rollback" else n
        repeated = n if case == "retry" else 0
        expected = {
            "windows": n,
            "before": {"stale": n, "changed": n - equal, "hidden": equal} if committed else clean,
            "after": clean,
            "reads": 4 * n + repeated,
            "selects": 2 * n + committed + repeated,
            "inserts": n,
            "callbacks": committed,
            "event_count": committed,
            "deliveries": committed + repeated,
            "acks": committed,
            "pending": 0,
            "outbox_sql": {"inserts": n, "selects": n + committed + repeated, "deletes": committed},
        }
        if repeated:
            expected["interrupted"] = clean
        ensure(canonical(row) == canonical(expected), "Review outbox costs and observations")
    ensure(result["protocol"] == sha256((ROOT / "OUTBOX.md").read_bytes()).hexdigest(), "Protocol changed")
    ensure(result["source"] == sha256((CLOCK / "windows.json").read_bytes()).hexdigest(), "Windows changed")


def evaluate(entries):
    ledger = open_ledger(entries * len(CASES))
    box = _Outbox()
    initial = ledger.count()
    cases = {}
    digest = sha256()
    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="outbox-reader") as pool:
        for group, case in enumerate(CASES):
            totals = Counter(callbacks=0, event_count=0, acks=0, pending=0)
            phases = {"before": Counter(), "after": Counter()}
            if case == "retry":
                phases["interrupted"] = Counter()
            start = ledger.selects, ledger.inserts
            box.sql = Counter(inserts=0, selects=0, deletes=0)
            with box.db.execute_wrapper(box.count_sql):
                for index, item in enumerate(entries, group * len(entries) + 1):
                    digest.update(_observe(pool, ledger, box, case, index, item, totals, phases))
            cases[case] = {
                **totals,
                **{key: dict(values) for key, values in phases.items()},
                "selects": ledger.selects - start[0],
                "inserts": ledger.inserts - start[1],
                "outbox_sql": dict(box.sql),
            }
    ensure(ledger.worker_id != get_ident(), "Expected a separate order reader")
    result = {
        "windows": len(entries),
        "equal": sum(old == new for _, old, new in entries),
        "initial": initial,
        "final": ledger.count(),
        "cases": cases,
        "source": sha256((CLOCK / "windows.json").read_bytes()).hexdigest(),
        "protocol": sha256((ROOT / "OUTBOX.md").read_bytes()).hexdigest(),
        "observations": digest.hexdigest(),
        "versions": {name: version(name) for name in ("django-oscar", "Django")},
    }
    check_rows(result, entries)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", type=Path)
    args = parser.parse_args()
    freeze_check()
    result = evaluate(windows())
    if args.check:
        ensure(canonical(result) == canonical(load(ROOT / "outbox.json")), "Outbox replay changed")
    else:
        write_new(args.write, result)
    print("每组窗口、清理前错单、清理后错单、实际订单 SELECT、实际待发表 SQL")
    for case, row in result["cases"].items():
        print(
            case,
            row["windows"],
            row["before"]["stale"],
            row["after"]["stale"],
            row["selects"],
            row["outbox_sql"],
        )


if __name__ == "__main__":
    main()

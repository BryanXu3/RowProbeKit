"""Observe Django object reuse and SQLite snapshot visibility in isolated local sessions."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from contextlib import closing, contextmanager, nullcontext
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "src"))

from rowprobekit import HistoryTrial, ok

try:
    import django
    from django.conf import settings
    from django.db import connection, models, transaction
except ModuleNotFoundError as exc:
    raise SystemExit(
        "Use a fresh interpreter with Django 5.2 installed and site packages enabled."
    ) from exc

if settings.configured:
    raise SystemExit("Run the visibility study in a fresh Python process.")
settings.configure(
    INSTALLED_APPS=[],
    DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": "", "OPTIONS": {"timeout": 0}}},
)
django.setup()

SNAPSHOT = Path(__file__).with_name("results.json")
OLD = 4200
CASES = {"equal": OLD, "different": 5700, "unchanged": None}
QUERIES = ("reuse", "clone", "fresh")
BOUNDARIES = ("session", "call")


def check(condition, message):
    if not condition:
        raise ValueError(message)


class Order(models.Model):
    id = models.IntegerField(primary_key=True)
    pence = models.IntegerField()

    class Meta:
        app_label = "visibility"
        db_table = "orders"
        managed = False


def latest_tool(strategy):
    """The read-only tool receives neither a phase nor the writer."""
    check(strategy in QUERIES, "Unknown query strategy")
    query = None

    def latest():
        nonlocal query
        if query is None or strategy == "fresh":
            query = Order.objects.order_by("-id")[:1]
        elif strategy == "clone":
            query = query.all()
        # Iteration evaluates this very QuerySet. Indexing an unevaluated one may clone it.
        (order,) = query
        return order

    return latest


class Row(NamedTuple):
    pk: int
    pence: int


def probe(db):
    return Row(*db.execute("SELECT id, pence FROM orders ORDER BY id DESC LIMIT 1").fetchone())


@contextmanager
def database():
    """Give every path and pass its own file, writer and read-only Django connection."""
    check(connection.connection is None, "Unexpected live Django connection")
    with TemporaryDirectory(prefix="order-visibility-") as directory:
        path = Path(directory) / "orders.sqlite3"
        with closing(sqlite3.connect(path, isolation_level=None, timeout=0)) as writer:
            check(writer.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",), "WAL unavailable")
            writer.execute("CREATE TABLE orders (id INTEGER PRIMARY KEY, pence INTEGER NOT NULL)")
            writer.execute("INSERT INTO orders VALUES (1, ?)", (OLD,))
            connection.settings_dict["NAME"] = str(path)
            try:
                connection.ensure_connection()
                reader = connection.connection
                reader.execute("PRAGMA query_only=ON")
                check(
                    reader is not writer and reader.execute("PRAGMA query_only").fetchone() == (1,),
                    "Expected independent read-only client",
                )
                check(reader.execute("PRAGMA journal_mode").fetchone() == ("wal",), "Reader is outside WAL")
                yield writer, reader
            finally:
                connection.close()
                connection.settings_dict["NAME"] = ""


def commit_next(writer, pence):
    writer.execute("BEGIN IMMEDIATE")
    writer.execute("INSERT INTO orders VALUES (2, ?)", (pence,))
    writer.commit()
    check(not writer.in_transaction, "Writer transaction did not close")


def measured_read(reader, tool):
    statements = []
    reader.set_trace_callback(statements.append)
    try:
        row = tool()
    finally:
        reader.set_trace_callback(None)
    check(
        all(s.upper().startswith("SELECT ") and "orders" in s for s in statements),
        "Unexpected statement in lookup",
    )
    return row, len(statements)


@contextmanager
def session(amount, strategy, boundary, traces):
    """The fixture commits before the after request, even on a cold single-step path."""
    check(boundary in BOUNDARIES, "Unknown transaction boundary")
    with database() as (writer, reader):
        tool = partial(probe, reader) if strategy == "reference" else latest_tool(strategy)
        phases, rows, selects = [], [], []
        commits = 0
        with transaction.atomic() if boundary == "session" else nullcontext():

            def dispatch(control):
                nonlocal commits
                phase = control["phase"]
                if phase == "after" and amount is not None:
                    commit_next(writer, amount)
                    commits += 1
                with transaction.atomic() if boundary == "call" else nullcontext():
                    row, count = measured_read(reader, tool)
                phases.append(phase)
                rows.append(row)
                selects.append(count)
                return ok({"pence": row.pence}, [f"order-{row.pk}"])

            yield dispatch
            # These probes run only after the final tool call. They cannot prime its snapshot.
            check(reader.in_transaction == (boundary == "session"), "Unexpected reader boundary")
            committed, visible = probe(writer), probe(reader)
        check(not reader.in_transaction, "Reader transaction did not close")
        released = probe(reader)
        expected = Row(2, amount) if amount is not None and "after" in phases else Row(1, OLD)
        check(committed == released == expected, "Committed order missing after transaction close")
        traces.append(
            {
                "phases": phases,
                "selects": selects,
                "orders": [row.pk for row in rows],
                "same_object": len(rows) == 2 and rows[0] is rows[1],
                "commits": commits,
                "writer": committed.pk,
                "reader": visible.pk,
                "released": released.pk,
            }
        )


def make_trial(amount):
    def step(phase, number, pence):
        return {
            "id": phase,
            "request": {"phase": phase},
            "expect": {"pence": pence},
            "sources": [f"order-{number}"],
        }

    after = step("after", 2, amount) if amount is not None else step("after", 1, OLD)
    return HistoryTrial(
        {
            "format": "rowprobekit/history-plan-v1",
            "name": "latest-order",
            "steps": [step("before", 1, OLD), after],
            "paths": [["before", "after"]],
        }
    )


def capture(trial, amount, strategy, boundary, counts):
    traces = []
    log = trial.capture(strategy, partial(session, amount, strategy, boundary, traces))
    schedule = [list(path) for path in trial.paths]
    check([t["phases"] for t in traces] == schedule * 2, "Incomplete path schedule")
    check(traces[:3] == traces[3:], "Measurements changed between passes")
    check(
        [r["results"] for r in log["runs"][:3]] == [r["results"] for r in log["runs"][3:]],
        "Responses changed between passes",
    )
    for trace in traces:
        counts["sessions"] += 1
        counts["cold_sessions"] += len(trace["phases"]) == 1
        counts["update_commits"] += trace["commits"]
        counts["lookups"] += len(trace["selects"])
        counts["selects"] += sum(trace["selects"])
    return log, traces[2]


def measure():
    counts = {
        name: dict.fromkeys(("sessions", "cold_sessions", "update_commits", "lookups", "selects"), 0)
        for name in ("reference", "candidate")
    }
    cold = dict.fromkeys(("pass", "review", "fail"), 0)
    rows = []
    for case, amount in CASES.items():
        trial = make_trial(amount)
        reference, _ = capture(trial, amount, "reference", "call", counts["reference"])
        for strategy in QUERIES:
            for boundary in BOUNDARIES:
                candidate, trace = capture(trial, amount, strategy, boundary, counts["candidate"])
                reports = trial.assess_both(reference, candidate)
                full = reports["full"]
                cold1, cold2, warm = full["paths"]
                for control in (cold1, cold2):
                    cold[control["gate"]] += 1
                    check(control["gate"] == "pass", "Cold control failed")
                check(warm["after"][0] == warm["after"][1], "Inconsistent warm comparison")
                first, last = warm["after"][0]
                check(first == {"reply": "match", "origin": "match"}, "Unexpected first read")
                check(full["summary"]["before"]["all"]["pass"] == 3, "Reference diverged")
                rows.append(
                    {
                        "case": case,
                        "query": strategy,
                        "transaction": boundary,
                        **{key: value for key, value in trace.items() if key != "phases"},
                        **last,
                        "gate": full["verdict"],
                        "reply_gate": reports["reply"]["verdict"],
                    }
                )
    return {
        "format": "rowprobekit/visibility-v1",
        "initial_pence": OLD,
        "insert_pence": CASES,
        "passes": 2,
        "cold_gates": cold,
        "counts": counts,
        "rows": rows,
    }


def encode(study):
    lines = [json.dumps(row) for row in study["rows"]]
    header = json.dumps({k: v for k, v in study.items() if k != "rows"}, indent=2)
    return header[:-2] + ',\n  "rows": [\n    ' + ",\n    ".join(lines) + "\n  ]\n}\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="replay and compare every recorded byte")
    mode.add_argument("--json", action="store_true", help="print the complete regenerated evidence")
    mode.add_argument(
        "--case",
        nargs=3,
        metavar=("CHANGE", "QUERY", "TRANSACTION"),
        help="replay the matrix and print one row, e.g. equal clone session",
    )
    args = parser.parse_args()
    if args.case and not all(
        value in options for value, options in zip(args.case, (CASES, QUERIES, BOUNDARIES), strict=True)
    ):
        parser.error("choose equal|different|unchanged, reuse|clone|fresh, session|call")
    study = measure()
    if args.case:
        (selected,) = (
            row for row in study["rows"] if [row["case"], row["query"], row["transaction"]] == args.case
        )
        print(json.dumps(selected, indent=2))
        return
    if args.json:
        print(encode(study), end="")
        return
    if args.check and encode(study).encode() != SNAPSHOT.read_bytes():
        raise SystemExit("Visibility measurements differ from the snapshot")
    print(f"Django {django.get_version()}, SQLite {sqlite3.sqlite_version}, two passes")
    for row in study["rows"]:
        print(
            row["case"],
            row["query"],
            row["transaction"],
            row["selects"],
            row["orders"],
            row["gate"],
            row["reply_gate"],
        )
    if args.check:
        print("All measurements agree with the snapshot.")


if __name__ == "__main__":
    main()

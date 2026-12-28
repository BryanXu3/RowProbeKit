"""Check manual transaction boundaries on a fresh socket-only PostgreSQL 17 fixture."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import Counter
from itertools import product
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from research.trigger_sets.visibility.postgres.cluster import private_cluster  # noqa: E402
from research.trigger_sets.visibility.postgres.measure import (  # noqa: E402
    DDL,
    LATEST,
    PREVIOUS,
    direct,
    reset,
)
from research.trigger_sets.visibility.postgres.model import ISOLATION, PRICES, require  # noqa: E402
from rowprobekit import check_visibility, selected_row  # noqa: E402

STAGES = ("lookup", "selected", "fetched_keys", "corroborate", "probe_before", "probe")
ACTIONS = ("commit", "rollback")


def trial(writer, reader, meter, start, stage, action):
    """Reader is in manual mode during the check. No atomic() block forbids ending it."""
    reset(writer)
    raw = reader.connection
    if start == "lazy":
        previous = direct(reader)
    reader.set_autocommit(False)
    try:
        if start == "held":
            previous = direct(reader)
        initial = raw.info.transaction_status.name
        require(initial == ("IDLE" if start == "lazy" else "INTRANS"), "Unexpected initial state")
        expected = PREVIOUS[0], PRICES["different"]
        with writer.transaction():
            updated = writer.execute(
                "UPDATE orders SET pence=%s WHERE id=%s RETURNING id, pence",
                [expected[1], expected[0]],
            ).fetchone()
        require(writer.info.transaction_status.name == "IDLE", "Update still pending")
        # The application's cache receives the update only after commit.
        cache = {updated[0]: updated[1]}
        committed = writer.execute(LATEST).fetchone()
        require(previous == PREVIOUS and committed == updated == expected, "Update not confirmed")

        meter.reads.clear()
        cuts = []
        keys, rows, events, rendered = (), (), (), None

        def observed(name, value=None):
            if stage == name:
                require(raw.info.transaction_status.name == "INTRANS", "No active transaction")
                getattr(reader, action)()
                require(raw.info.transaction_status.name == "IDLE", "Transaction remained active")
                cuts.append(name)
            return value

        def lookup():
            nonlocal keys, rows, events, rendered
            meter.keys = []
            if stage == "ordinary":
                key, amount = direct(reader)
            else:
                # The key comes from the reader. A fresh cached amount can mask an old snapshot.
                with reader.cursor() as cursor:
                    cursor.execute("SELECT id FROM orders ORDER BY id DESC LIMIT 1")
                    key = cursor.fetchone()[0]
                amount = cache[key]
            keys, meter.keys = tuple(meter.keys), None
            require(meter.reads == [(initial, "INTRANS")], "Unexpected lookup transaction")
            card = SimpleNamespace(key=key, amount=amount)
            rows, events = ((card, card.key),), ((card, card.amount),)
            rendered = card.amount
            return observed("lookup", (card.key, rendered))

        def selected():
            return observed("selected", selected_row(rows, events, rendered=rendered, direct=True))

        def probe():
            # Ending the old snapshot before the query can be hidden by an implicit BEGIN.
            observed("probe_before")
            return observed("probe", direct(reader))

        result = check_visibility(
            reader,
            previous=previous,
            expected=expected,
            committed=committed,
            lookup=lookup,
            selected=selected,
            fetched_keys=lambda: observed("fetched_keys", keys),
            corroborate=lambda: observed("corroborate", len(meter.reads)),
            probe=probe,
        )
        require(cuts == ([stage] if action else []), "Unexpected interruption schedule")
        require(keys == (expected[0],) and reader.connection is raw, "Unexpected row or reader")
        require(not reader.get_autocommit() and not reader.in_atomic_block, "Changed Django flags")
        return {
            "start": start,
            "stage": stage,
            "action": action,
            "verdict": result["verdict"],
            "finding": result["finding"],
            "probe_selects": len(meter.reads) - 1,
            "probe_reopened": meter.reads[1:] == [("IDLE", "INTRANS")],
        }
    finally:
        reader.rollback()
        reader.set_autocommit(True)


def schedule(writer, reader, meter):
    rows = []
    settings = [("ordinary", None), ("cache", None), *product(STAGES, ACTIONS)]
    for level, isolation in ISOLATION.items():
        with reader.cursor() as cursor:
            cursor.execute("SET SESSION CHARACTERISTICS AS TRANSACTION ISOLATION LEVEL " + isolation)
            cursor.execute("SHOW transaction_isolation")
            require(cursor.fetchone() == (isolation.lower(),), "Unexpected isolation level")
            cursor.execute("SHOW transaction_read_only")
            require(cursor.fetchone() == ("on",), "Writable reader")
        for start, (stage, action) in product(("held", "lazy"), settings):
            row = trial(writer, reader, meter, start, stage, action)
            rows.append({"level": level, **row})
    return rows


def live(bindir):
    # Run only in a fresh interpreter. Never use connection services or a caller's database settings.
    for key in tuple(os.environ):
        if key.startswith("PG") or key == "DJANGO_SETTINGS_MODULE":
            del os.environ[key]
    import django
    import psycopg
    from django.conf import settings

    require(not settings.configured and django.VERSION[:2] == (5, 2), "Use a fresh Django 5.2 process")
    meter = SimpleNamespace(reads=[], keys=None)

    class Meter(psycopg.ClientCursor):
        def execute(self, query, *args, **kwargs):
            before = self.connection.info.transaction_status.name
            result = super().execute(query, *args, **kwargs)
            if isinstance(query, str) and query.lstrip().upper().startswith("SELECT "):
                meter.reads.append((before, self.connection.info.transaction_status.name))
            return result

        def fetchone(self):
            row = super().fetchone()
            if meter.keys is not None and row is not None:
                meter.keys.append(row[0])
            return row

    with private_cluster(bindir) as socket:
        options = {"connect_timeout": 5, "passfile": str(Path(socket) / "unused-passfile")}
        settings.configure(
            INSTALLED_APPS=[],
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.postgresql",
                    "NAME": "postgres",
                    "USER": "fixture_reader",
                    "HOST": socket,
                    "PORT": "5432",
                    "OPTIONS": {"cursor_factory": Meter, **options},
                }
            },
        )
        django.setup()
        from django.db import connection

        with psycopg.connect(
            host=socket, port=5432, dbname="postgres", user="fixture_owner", autocommit=True, **options
        ) as writer:
            require(writer.info.server_version // 10000 == 17, "Use PostgreSQL 17")
            require(writer.execute("SHOW listen_addresses").fetchone() == ("",), "TCP listener enabled")
            writer.execute(DDL)
            try:
                with connection.cursor() as cursor:
                    cursor.execute(
                        "SELECT pg_backend_pid(), current_user, "
                        "has_table_privilege('orders', 'INSERT,UPDATE,DELETE,TRUNCATE')"
                    )
                    pid, role, mutable = cursor.fetchone()
                    require(
                        role == "fixture_reader" and pid != writer.info.backend_pid and not mutable,
                        "Expected separate, restricted reader",
                    )
                return schedule(writer, connection, meter)
            finally:
                connection.close()


def verify(rows):
    unique = {(r["level"], r["start"], r["stage"], r["action"]) for r in rows}
    require(len(rows) == len(unique) == 84, "Missing or duplicated cases")
    for row in rows:
        require(row["probe_reopened"] == (row["stage"] == "probe_before"), "Wrong probe boundary")
        if row["action"]:
            expected = "review", "reader_changed", int(row["stage"] in ("probe_before", "probe"))
        elif row["start"] == "held" and row["level"] != "rc":
            if row["stage"] == "ordinary":
                expected = "fail", "reader_behind", 1
            else:
                expected = "review", "reader_conflict", 1
        else:
            expected = "pass", "current", 1
        require((row["verdict"], row["finding"], row["probe_selects"]) == expected, "Gate disagreement")


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--postgres-bin", type=Path, required=True)
    parser.add_argument("--json", action="store_true", help="include each redacted observation")
    args = parser.parse_args()
    try:
        rows = live(args.postgres_bin)
        verify(rows)
    except Exception:  # noqa: BLE001 - never expose local paths or database diagnostics.
        print("Boundary checks failed", file=sys.stderr)
        return 1
    data = {
        "cases": len(rows),
        "findings": Counter(r["finding"] for r in rows),
        "probe_selects": sum(r["probe_selects"] for r in rows),
        "probe_reopened": sum(r["probe_reopened"] for r in rows),
    }
    if args.json:
        data["rows"] = rows
    print(json.dumps(data))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

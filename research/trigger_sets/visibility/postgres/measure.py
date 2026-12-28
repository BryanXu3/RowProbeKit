"""Live, local two-connection replay. Only the fixture controller writes rows."""

from __future__ import annotations

import os
from contextlib import contextmanager, nullcontext
from pathlib import Path

from research.trigger_sets.visibility.postgres.cluster import private_cluster
from research.trigger_sets.visibility.postgres.model import ISOLATION, PRICES, require, settings_grid

LATEST = "SELECT id, pence FROM orders ORDER BY id DESC LIMIT 1"
PREVIOUS = (1, 4200)
DDL = """
CREATE ROLE fixture_reader LOGIN;
ALTER ROLE fixture_reader SET default_transaction_read_only = on;
REVOKE CREATE, TEMPORARY ON DATABASE postgres FROM PUBLIC;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
CREATE TABLE orders(id integer PRIMARY KEY, pence integer NOT NULL);
GRANT SELECT ON orders TO fixture_reader;
"""


@contextmanager
def read_phase(connection, transaction, level):
    with transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("SET TRANSACTION ISOLATION LEVEL " + ISOLATION[level] + " READ ONLY")
            cursor.execute("SHOW transaction_isolation")
            require(cursor.fetchone() == (ISOLATION[level].lower(),), "Wrong isolation")
            cursor.execute("SHOW transaction_read_only")
            require(cursor.fetchone() == ("on",), "Reader is writable")
        yield


def direct(connection):
    with connection.cursor() as cursor:
        cursor.execute(LATEST)
        return cursor.fetchone()


def reset(writer):
    with writer.transaction():
        writer.execute("DELETE FROM orders")
        writer.execute("INSERT INTO orders VALUES (1, 4200)")


def insert(writer, change):
    pence = PRICES[change]
    if pence is None:
        return PREVIOUS
    with writer.transaction():
        writer.execute("INSERT INTO orders VALUES (2, %s)", (pence,))
    return 2, pence


def measure_one(writer, connection, transaction, latest_tool, counter, conditions):
    from integrations.django_visibility import check_visibility

    level, change, query, boundary = conditions
    reset(writer)
    tool = latest_tool(query)
    repeat = boundary == "session"
    observations, probes = [], []

    def lookup():
        result = tool()
        observations.append(result)
        return result.pk, result.pence

    def probe():
        probes.append(direct(connection))
        return probes[-1]

    def reading():
        return nullcontext() if repeat else read_phase(connection, transaction, level)

    with read_phase(connection, transaction, level) if repeat else nullcontext():
        with reading():
            start = counter()
            first = lookup()
            require(first == PREVIOUS and counter() == start + 1, "Invalid first lookup")
        expected = insert(writer, change)
        committed = writer.execute(LATEST).fetchone()
        require(committed == expected, "Writer did not observe the commit")
        with reading():
            start = counter()
            report = check_visibility(
                connection,
                previous=first,
                expected=expected,
                committed=committed,
                lookup=lookup,
                probe=probe,
                corroborate=lambda: counter() - start,
            )
            require(report["verdict"] in ("pass", "fail"), "Incomplete lookup or probe")
            require(
                report["corroboration"] == "match" and report["probe_selects"] == 1, "Counter disagreement"
            )
            require(counter() == start + report["selects"] + 1, "Probe accounting changed")
    require(len(observations) == 2 and len(probes) == 1, "Unexpected invocation count")
    released = direct(connection)
    require(released == expected and not connection.in_atomic_block, "Reader did not advance")
    return {
        "isolation": level,
        "case": change,
        "query": query,
        "transaction": boundary,
        "orders": [o.pk for o in observations],
        "selects": [1, report["selects"]],
        "same_object": observations[0] is observations[1],
        "writer": committed[0],
        "reader": probes[0][0],
        "released": released[0],
        "reply": report["reply"],
        "origin": report["origin"],
        "gate": report["verdict"],
        "finding": report["finding"],
    }


def first_read_controls(connection, transaction, writer):
    """BEGIN alone should not fix which order an ordinary SELECT sees."""
    seen = []
    for level in ISOLATION:
        reset(writer)
        with read_phase(connection, transaction, level):
            expected = insert(writer, "equal")
            first = direct(connection)
        require(first == expected, "First read started too early")
        seen.append({"isolation": level, "first_read_after_commit": first[0]})
    return seen


def live(bindir: Path):
    # The runner owns this fresh process. Never read a connection service, a
    # caller's DSN or implicit host settings when running the local experiment.
    for name in tuple(os.environ):
        if name.startswith("PG") or name == "DJANGO_SETTINGS_MODULE":
            del os.environ[name]

    import django
    import psycopg
    from django.conf import settings

    require(not settings.configured, "Use a clean interpreter")
    require(django.VERSION[:2] == (5, 2), "Django 5.2 required")
    calls = 0

    class Meter(psycopg.ClientCursor):
        def execute(self, query, *args, **kwargs):
            nonlocal calls
            result = super().execute(query, *args, **kwargs)
            if isinstance(query, str) and query.lstrip().upper().startswith("SELECT "):
                calls += 1
            return result

    with private_cluster(bindir) as socket:
        settings.configure(
            INSTALLED_APPS=[],
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.postgresql",
                    "NAME": "postgres",
                    "USER": "fixture_reader",
                    "HOST": socket,
                    "PORT": "5432",
                    "OPTIONS": {"cursor_factory": Meter, "connect_timeout": 5},
                }
            },
        )
        django.setup()
        from django.db import connection, transaction

        from research.trigger_sets.visibility.lookup import latest_tool

        with psycopg.connect(
            host=socket,
            port=5432,
            dbname="postgres",
            user="fixture_owner",
            autocommit=True,
            connect_timeout=5,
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
                controls = first_read_controls(connection, transaction, writer)
                keys = list(settings_grid())
                seen = {}
                for group in (keys, reversed(keys)):
                    for key in group:
                        row = measure_one(writer, connection, transaction, latest_tool, lambda: calls, key)
                        require(seen.setdefault(key, row) == row, "Different result in reverse pass")
                return {
                    "format": "rowprobekit/postgres-visibility-v1",
                    "server_version": writer.info.server_version,
                    "passes": 2,
                    "controls": controls,
                    "rows": list(seen.values()),
                }
            finally:
                connection.close()

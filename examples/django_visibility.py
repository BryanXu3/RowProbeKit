"""Run with an installed RowProbeKit and Django. Try fresh, reuse-count or unknown."""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory


def example(path, mode):
    import django
    from django.conf import settings

    from rowprobekit.django_visibility import check_visibility

    settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": path}})
    django.setup()
    from django.db import connection, models

    class Order(models.Model):
        pence = models.IntegerField()

        class Meta:
            app_label = "sample"
            db_table = "orders"

    latest = "SELECT id, pence FROM orders ORDER BY id DESC LIMIT 1"
    with closing(sqlite3.connect(path, isolation_level=None)) as writer, closing(connection):
        writer.execute("CREATE TABLE orders(id INTEGER PRIMARY KEY, pence INTEGER)")
        writer.execute("INSERT INTO orders VALUES (1, 4200)")
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA query_only=ON")
        orders = Order.objects.order_by("-id").values_list("id", "pence")[:1]
        previous = next(iter(orders))
        expected = (2, 4200)
        writer.execute("INSERT INTO orders VALUES (?, ?)", expected)
        committed = None if writer.in_transaction else writer.execute(latest).fetchone()

        # This fixture knows both projections. An unknown shape invalidates the log.
        keys = []

        def observe(cursor, row):
            fields = tuple(col[0] for col in cursor.description)
            if fields == ("id", "pence"):
                keys.append(row[0])
            elif fields != ("__count",):
                keys.append(None)
            return row

        def lookup():
            db = connection.connection
            saved = db.row_factory
            db.row_factory = observe
            try:
                if mode == "reuse-count":
                    Order.objects.count()
                    return next(iter(orders))
                return next(iter(orders.all()))
            finally:
                db.row_factory = saved

        def probe():
            with connection.cursor() as cursor:
                cursor.execute(latest)
                return cursor.fetchone()

        return check_visibility(
            connection,
            previous=previous,
            expected=expected,
            committed=committed,
            lookup=lookup,
            probe=probe,
            fetched_keys=lambda: None if mode == "unknown" else tuple(keys),
        )


def main(args):
    if args not in ([], ["fresh"], ["reuse-count"], ["unknown"]):
        print("Usage: python django_visibility.py [fresh|reuse-count|unknown]", file=sys.stderr)
        return 2
    try:
        with TemporaryDirectory() as root:
            result = example(Path(root) / "sample.sqlite3", args[0] if args else "fresh")
    except ImportError:
        result = {"verdict": "error", "finding": "dependency_error"}
    except Exception:  # noqa: BLE001 - no driver details in this disposable demonstration.
        result = {"verdict": "error", "finding": "fixture_error"}
    print(json.dumps(result))
    return {"pass": 0, "fail": 1, "review": 3, "error": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

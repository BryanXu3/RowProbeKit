"""Check the declared order and the one Django actually renders, in one lookup.

Try wrong-display. Two orders cost the same. The declared key passes while
the observed key fails. Only a pass exits 0. Failure, error and review exit 1, 2 and 3.
"""

import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

MODES = ("normal", "wrong-display", "wrong-claim", "hidden", "missing-rows", "broken")


def example(path, mode):
    import django
    from django.conf import settings

    from rowprobekit import check_visibility, selected_row

    settings.configure(DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": path}})
    django.setup()
    from django.db import connection, models
    from django.template import Context, Engine, Library
    from django.template.base import VariableNode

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
        first = Order.objects.latest("id")
        previous, expected = (first.pk, first.pence), (2, 4200)
        writer.execute("INSERT INTO orders VALUES (?, ?)", expected)
        committed = None if writer.in_transaction else writer.execute(latest).fetchone()

        keys, events = [], []
        engine, filters = Engine(), Library()

        @filters.filter
        def amount(order):
            if mode == "broken":
                raise RuntimeError()
            events.append((order, order.pence))
            return str(order.pence)

        engine.template_builtins.append(filters)
        source = "{{ orders.1|amount }}" if mode == "wrong-display" else "{{ orders.0|amount }}"
        if mode == "hidden":
            source = "{% with unused=orders.0|amount %}{{ orders.1.pence }}{% endwith %}"
        template = engine.from_string(source)
        # A hidden call can produce the same text without supplying the output.
        nodes = template.nodelist
        direct = (
            len(nodes) == 1
            and type(nodes[0]) is VariableNode
            and nodes[0].filter_expression.filters == [(amount, [])]
        )

        def fetched(cursor, row):
            fields = tuple(col[0] for col in cursor.description)
            keys.append(row[0] if fields == ("id", "pence") else None)
            return row

        rows, rendered = (), None

        def lookup():
            nonlocal rows, rendered
            db = connection.connection
            saved, db.row_factory = db.row_factory, fetched
            try:
                page = tuple(Order.objects.order_by("-id"))
                rows = tuple((order, order.pk) for order in page)
                declared = page[1 if mode == "wrong-claim" else 0].pk
                rendered = int(template.render(Context({"orders": page}, use_l10n=False)))
                return declared, rendered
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
            fetched_keys=lambda: None if mode == "missing-rows" else tuple(keys),
            selected=lambda: selected_row(rows, tuple(events), rendered=rendered, direct=direct),
        )


def main(args):
    if args == ["--help"]:
        print(__doc__)
        print("Modes", ", ".join(MODES))
        return 0
    if len(args) > 1 or (args and args[0] not in MODES):
        print("Choose one mode from", ", ".join(MODES), file=sys.stderr)
        return 2
    try:
        with TemporaryDirectory() as root:
            result = example(Path(root) / "sample.sqlite3", args[0] if args else "normal")
    except ImportError:
        result = {"verdict": "error", "finding": "dependency_error"}
    except Exception:  # noqa: BLE001 - keep driver details private.
        result = {"verdict": "error", "finding": "fixture_error"}
    print(json.dumps(result))
    return {"pass": 0, "fail": 1, "review": 3, "error": 2}[result["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

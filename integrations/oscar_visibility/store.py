"""A disposable Oscar schema and two Django connections. Run in a fresh interpreter."""

from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.metadata import version
from itertools import count
from pathlib import Path
from secrets import token_hex
from tempfile import TemporaryDirectory

DJANGO = "5.2.20"
OSCAR = "4.2.1"
PRIOR = 4200


def check(condition, message):
    if not condition:
        raise ValueError(message)


@contextmanager
def open_store():
    import django
    from django.conf import settings
    from oscar import INSTALLED_APPS, defaults

    check(not settings.configured, "Run in an unconfigured Python process")
    check(django.get_version() == DJANGO and version("django-oscar") == OSCAR, "Use the pinned environment")
    with TemporaryDirectory(prefix="order-history-") as root:
        settings.configure(
            SECRET_KEY=token_hex(),
            INSTALLED_APPS=INSTALLED_APPS,
            DATABASES={
                alias: {
                    "ENGINE": "django.db.backends.sqlite3",
                    "NAME": str(Path(root) / "history.sqlite3"),
                    "OPTIONS": {"timeout": 0},
                }
                for alias in ("default", "writer")
            },
            HAYSTACK_CONNECTIONS={"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}},
            TIME_ZONE="UTC",
            USE_TZ=True,
            SITE_ID=1,
            **{key: val for key, val in vars(defaults).items() if key.startswith("OSCAR_")},
        )
        django.setup()
        from django.core.management import call_command
        from django.db import connections

        reader, writer = connections["default"], connections["writer"]
        try:
            with reader.cursor() as cursor:
                check(cursor.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",), "WAL unavailable")
            call_command("migrate", verbosity=0, interactive=False)
            with reader.cursor() as cursor:
                cursor.execute("PRAGMA query_only=ON")
                check(cursor.execute("PRAGMA query_only").fetchone() == (1,), "Reader accepts writes")
            with writer.cursor() as cursor:
                check(cursor.execute("PRAGMA journal_mode").fetchone() == ("wal",), "Writer outside WAL")
            check(reader.connection is not writer.connection, "Expected two independent connections")
            yield Store(reader, writer)
        finally:
            connections.close_all()


def _order(user, position, pence):
    from oscar.apps.order.models import Order

    total = Decimal(pence).scaleb(-2)
    return Order(
        user_id=user.pk,
        number=f"unit-{user.pk}-{position}",
        date_placed=datetime(2020, 1, 1, tzinfo=UTC) + timedelta(minutes=position),
        currency="GBP",
        total_incl_tax=total,
        total_excl_tax=total,
    )


def read_back(db, user):
    """An independent parameterized reader, outside Oscar's view and model manager."""
    with db.cursor() as cursor:
        cursor.execute(
            "SELECT number, total_incl_tax FROM order_order WHERE user_id = %s "
            "ORDER BY date_placed DESC LIMIT 1",
            [user.pk],
        )
        number, total = cursor.fetchone()
    return number, int(Decimal(str(total)) * 100)


class Store:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.serial = count()

    def seed(self, amount):
        from django.contrib.auth import get_user_model
        from oscar.apps.order.models import Order

        model = get_user_model()
        buyer, other = model.objects.using("writer").bulk_create(
            [model(username=f"fixture-{next(self.serial)}", password="!") for _ in range(2)]
        )
        target = PRIOR if amount is None else amount
        prior, later = _order(buyer, 1, PRIOR), _order(buyer, 2, target)
        # A different buyer has a newer order for exactly the target amount.
        Order.objects.using("writer").bulk_create([prior, _order(other, 3, target)])
        return buyer, (prior.number, PRIOR), later

    def publish(self, later):
        from django.db import transaction

        acknowledgements = []
        with transaction.atomic(using="writer", durable=True):
            later.save(using="writer", force_insert=True)
            transaction.on_commit(lambda: acknowledgements.append(True), using="writer")
        check(acknowledgements == [True] and self.writer.get_autocommit(), "Missing commit acknowledgement")


def first_page(user):
    """Invoke the unchanged customer GET, including form setup and default pagination."""
    from django.test import RequestFactory
    from oscar.apps.customer.views import OrderHistoryView

    request = RequestFactory().get("/accounts/orders/")
    request.user = user
    response = OrderHistoryView.as_view()(request)
    check(response.status_code == 200, "Order history unavailable")
    return response.context_data["orders"]


class Reads:
    """Count SQLite SELECTs and independently observe the rows fetched by the view."""

    def __init__(self):
        self.selects = self.counts = self.pages = self.commits = 0
        self.delivered = []
        self.complete = False

    def order_keys(self, buyer):
        """Only accept complete coverage of the pinned view's COUNT and order queries."""
        if not self.complete or self.selects != self.counts + self.pages:
            return None
        if any(owner != buyer for owner, _ in self.delivered):
            return None
        return tuple(number for _, number in self.delivered)

    def trace(self, statement):
        operation = statement.lstrip().upper()
        self.selects += operation.startswith("SELECT ")
        self.commits += operation == "COMMIT"

    def observe(self, execute, sql, params, many, context):
        cursor = execute(sql, params, many, context)
        if sql.startswith("SELECT ") and ' FROM "order_order"' in sql:
            fields = [column[0] for column in cursor.description]
            if fields == ["__count"] and sql.startswith("SELECT COUNT("):
                self.counts += 1
            elif fields.count("user_id") == fields.count("number") == 1:
                self.pages += 1
                owner, number = fields.index("user_id"), fields.index("number")
                check(cursor.row_factory is None, "Unexpected cursor observer")

                def receive(_cursor, row):
                    self.delivered.append((row[owner], row[number]))
                    return row

                cursor.row_factory = receive
        return cursor

    @contextmanager
    def watch(self, reader):
        self.complete = False
        reader.connection.set_trace_callback(self.trace)
        try:
            with reader.execute_wrapper(self.observe):
                yield
            self.complete = True
        finally:
            reader.connection.set_trace_callback(None)

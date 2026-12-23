"""One disposable Oscar ledger, with a main-thread writer and a read-only worker."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from importlib.metadata import version
from secrets import token_hex
from threading import Lock, current_thread, main_thread
from time import perf_counter

from ..oscar_orders.shop import EPOCH, Shop

_MAX_GAP = (datetime.max.replace(tzinfo=UTC) - EPOCH) // timedelta(minutes=1)


def _main_only():
    if current_thread() is not main_thread():
        raise RuntimeError("The ledger writer must run on the main thread")


def _check_connection(*, reader):
    from django.db import connection

    with connection.cursor() as cursor:
        if any(path for _, _, path in cursor.execute("PRAGMA database_list")):
            raise RuntimeError("Expected an in-memory database")
        if cursor.execute("PRAGMA temp_store").fetchone() != (2,):
            raise RuntimeError("Expected in-memory temporary storage")
        if reader:
            cursor.execute("PRAGMA query_only=ON")
            if cursor.execute("PRAGMA query_only").fetchone() != (1,):
                raise RuntimeError("Expected a read-only worker connection")


def _invoice(user, suffix, minute, pence):
    from oscar.apps.order.models import Order

    total = Decimal(pence).scaleb(-2)
    return Order(
        user=user,
        number=f"{user.username}-{suffix}",
        date_placed=EPOCH + timedelta(minutes=minute),
        currency="GBP",
        total_incl_tax=total,
        total_excl_tax=total,
    )


class Ledger:
    def __init__(self, entries, users, shop):
        self._entries = entries
        self._users = users
        self._shop = shop
        self._committed = set()
        self._worker = None
        self._lock = Lock()
        self.inserts = 0

    @property
    def worker_id(self):
        return self._worker.ident if self._worker is not None else None

    @property
    def selects(self):
        return self._shop.selects

    def _buyer(self, index):
        if type(index) is not int or not 1 <= index <= len(self._entries):
            raise ValueError("Invalid customer index")
        return f"h{index:04d}"

    def latest(self, index: int) -> tuple[str, int]:
        buyer = self._buyer(index)
        worker = current_thread()
        with self._lock:
            if worker is main_thread() or (self._worker is not None and worker is not self._worker):
                raise RuntimeError("Expected one persistent reader thread")
            if self._worker is None:
                _check_connection(reader=True)
                self._worker = worker
        return self._shop.lookup(buyer, 1)

    def place(self, index: int, on_commit, *, rollback: bool = False, stage=None) -> None:
        from django.db import transaction

        _main_only()
        buyer = self._buyer(index)
        if index in self._committed:
            raise ValueError("Customer already has a committed order")
        if not callable(on_commit) or type(rollback) is not bool:
            raise ValueError("Expected an on-commit callback and a boolean rollback flag")
        gap, _, pence = self._entries[index - 1]
        with transaction.atomic(durable=True):
            _invoice(self._users[buyer], "last", gap, pence).save(force_insert=True)
            self.inserts += 1  # The INSERT ran even if this transaction rolls back.
            if stage is not None:
                stage()
            transaction.on_commit(lambda: self._committed.add(index))
            transaction.on_commit(on_commit)
            if rollback:
                transaction.set_rollback(True)

    def count(self) -> int:
        from oscar.apps.order.models import Order

        _main_only()
        return Order.objects.count()


def open_ledger(entries) -> Ledger:
    """Seed one prior order per customer in a fresh process. No external settings or paths."""
    _main_only()
    if not isinstance(entries, list) or not entries:
        raise ValueError("Expected a non-empty list of invoice windows")
    for entry in entries:
        if (
            not isinstance(entry, (list, tuple))
            or len(entry) != 3
            or not all(type(v) is int and v > 0 for v in entry)
            or entry[0] > _MAX_GAP
            or max(entry[1:]) >= 10**12  # Oscar's 12-digit total includes two decimal places.
        ):
            raise ValueError("Invalid invoice window")
    entries = tuple(map(tuple, entries))

    start = perf_counter()
    import django
    from django.conf import settings

    if settings.configured:
        raise RuntimeError("Run the Oscar ledger in a fresh process without Django settings")
    if django.get_version() != "5.2.20" or version("django-oscar") != "4.2.1":
        raise RuntimeError("Expected Django 5.2.20 and django-oscar 4.2.1")
    from oscar import INSTALLED_APPS, defaults

    settings.configure(
        SECRET_KEY=token_hex(),
        INSTALLED_APPS=INSTALLED_APPS,
        DATABASES={
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": f"file:ledger-{token_hex(16)}?mode=memory&cache=shared",
                "OPTIONS": {"init_command": "PRAGMA temp_store=MEMORY"},
            }
        },
        HAYSTACK_CONNECTIONS={"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}},
        TIME_ZONE="UTC",
        USE_TZ=True,
        SITE_ID=1,
        **{key: value for key, value in vars(defaults).items() if key.startswith("OSCAR_")},
    )
    django.setup()
    from django.contrib.auth import get_user_model
    from django.core.management import call_command
    from oscar.apps.order.models import Order

    _check_connection(reader=False)
    ready = perf_counter()
    call_command("migrate", verbosity=0, interactive=False)
    migrated = perf_counter()
    model = get_user_model()
    users = {}
    for offset in range(0, len(entries), 1000):
        batch = entries[offset : offset + 1000]
        people = model.objects.bulk_create(
            [model(username=f"h{i:04d}", password="!") for i in range(offset + 1, offset + len(batch) + 1)]
        )
        users.update((user.username, user) for user in people)
        Order.objects.bulk_create(
            [_invoice(user, "prev", 0, row[1]) for user, row in zip(people, batch, strict=True)]
        )
    shop = Shop(
        users,
        boot_seconds=ready - start,
        migrate_seconds=migrated - ready,
        load_seconds=perf_counter() - migrated,
    )
    return Ledger(entries, users, shop)

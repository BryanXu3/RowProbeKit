"""Schedule local API requests from the frozen invoices before importing Django."""

import json
import secrets
from collections import defaultdict
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).parent
SAMPLE = HERE.parent / "oscar_orders" / "sample.json"
DIGEST = "08e877d4ea1eaadb82bba377b3c95cff5eba760029b1603cab42d783d59d7f7a"
SHARED = ("native", "equal_swap", "different_swap", "missing_event")
ARMS = {
    "list": (
        *SHARED,
        "partial_swap",
        "renderer_equal",
        "renderer_different",
        "after_render",
        "tag_identity",
        "tagged_swap",
        "tag_loss",
    ),
    "detail": (*SHARED, "detached", "extra_read"),
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


@dataclass(frozen=True)
class Invoice:
    buyer: str
    minute: int
    order: str
    pence: int


@dataclass(frozen=True)
class Request:
    endpoint: str
    rows: tuple[Invoice, ...]
    page: int
    total: int
    pair: tuple[Invoice, ...] = ()

    @property
    def url(self):
        if self.endpoint == "detail":
            return f"/orders/{self.rows[0].order}/"
        return f"/orders/?page={self.page}"

    @property
    def buyer(self):
        return self.rows[0].buyer

    def details(self):
        # For paired controls, issue a separate request in each direction.
        for row in self.pair or self.rows:
            peer = tuple(other for other in self.pair if other != row)
            yield Request("detail", (row,), 1, 1, (row, *peer) if peer else ())


def schedule():
    raw = SAMPLE.read_bytes()
    require(sha256(raw).hexdigest() == DIGEST, "Frozen invoice input changed")
    ledger = defaultdict(list)
    for record in json.loads(raw)["orders"]:
        invoice = Invoice(**record)
        ledger[invoice.buyer].append(invoice)

    jobs = {endpoint: {arm: [] for arm in arms} for endpoint, arms in ARMS.items()}
    for invoices in ledger.values():
        # Do not rely on insertion order, API replies or the database to choose a pair.
        invoices.sort(key=lambda row: -row.minute)
        for start in range(0, len(invoices), 20):
            rows = tuple(invoices[start : start + 20])
            page = Request("list", rows, start // 20 + 1, len(invoices))
            first = {}
            for left, right in combinations(rows, 2):
                key = "equal" if left.pence == right.pence else "different"
                first.setdefault(key, (left, right))
            for endpoint, arms in jobs.items():
                for arm, requests in arms.items():
                    kind = "different" if "different" in arm else "equal"
                    if arm != "native" and kind not in first:
                        continue
                    job = page if arm == "native" else replace(page, pair=first[kind])
                    requests.extend((job,) if endpoint == "list" else job.details())
    return tuple(row for group in ledger.values() for row in group), jobs


def setup_django(urlconf="integrations.drf_orders.service"):
    """Configure only a private in-memory database, never an application setting."""
    import django
    import rest_framework
    from django.conf import settings

    require(django.get_version() == "5.2.20", "Unexpected Django version")
    require(rest_framework.VERSION == "3.18.3", "Unexpected DRF version")
    settings.configure(
        ROOT_URLCONF=urlconf,
        SECRET_KEY=secrets.token_hex(32),
        ALLOWED_HOSTS=["testserver"],
        DATABASES={"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}},
        REST_FRAMEWORK={"UNAUTHENTICATED_USER": None, "DEFAULT_AUTHENTICATION_CLASSES": []},
        USE_I18N=False,
    )
    django.setup()


def configure(invoices):
    """Start the read-only fixture used by the fixed-ledger studies."""
    setup_django()
    from django.db import connection

    from .service import Order

    with connection.schema_editor() as schema:
        schema.create_model(Order)
    Order.objects.bulk_create(Order(**vars(item)) for item in sorted(invoices, key=lambda x: x.minute))
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA query_only = ON")
        cursor.execute("PRAGMA query_only")
        require(cursor.fetchone() == (1,), "Expected a read-only fixture")

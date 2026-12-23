"""A local Oscar storefront for one fresh, single-threaded Python process."""

from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import timedelta
from decimal import Decimal
from secrets import token_hex

from ..oscar_orders.shop import EPOCH


@dataclass(frozen=True, slots=True)
class Page:
    html: str = field(repr=False)
    status: int
    selects: int
    order_selects: int
    count_selects: int
    line_selects: int
    delivered: tuple[str, ...] = field(repr=False)


class _Reads:
    """Observe the SQL emitted by the pinned Django/Oscar SQLite ORM."""

    def __init__(self):
        self.selects = self.order_selects = self.count_selects = self.line_selects = 0
        self.delivered = []

    def __call__(self, execute, sql, params, many, context):
        cursor = execute(sql, params, many, context)
        if sql.startswith("SELECT "):
            self.selects += 1
            if ' FROM "order_line"' in sql:
                self.line_selects += 1
            if ' FROM "order_order"' in sql:
                self.order_selects += 1
                if sql.startswith("SELECT COUNT("):
                    self.count_selects += 1
                else:
                    index = [column[0] for column in cursor.description].index("number")

                    def record(_cursor, row):
                        self.delivered.append(row[index])
                        return row

                    # SQLite calls this only on fetch, on this order cursor alone.
                    cursor.row_factory = record
        return cursor


class Store:
    def __init__(self, users, page_size):
        self._users = users
        self.page_size = page_size

    def client(self, buyer: str):
        from django.test import Client

        client = Client()
        client.force_login(self._users[buyer])
        return client

    def page(self, client, page: int = 1, *, trace: bool = True) -> Page:
        from django.db import connection
        from django.urls import reverse

        reads = _Reads()
        with connection.execute_wrapper(reads) if trace else nullcontext():
            response = client.get(reverse("customer:order-list"), {"page": page})
        return Page(
            response.content.decode(response.charset),
            response.status_code,
            reads.selects,
            reads.order_selects,
            reads.count_selects,
            reads.line_selects,
            tuple(reads.delivered),
        )


def open_store(rows: list[dict]) -> Store:
    """Seed local aliases, totals and empty baskets, then lock the in-memory database."""
    import django
    from django.conf import settings

    if settings.configured:
        raise RuntimeError("Run this storefront in a fresh Django process")
    from oscar import INSTALLED_APPS, defaults

    settings.configure(
        SECRET_KEY=token_hex(),
        INSTALLED_APPS=INSTALLED_APPS,
        DATABASES={
            "default": {
                "ENGINE": "django.db.backends.sqlite3",
                "NAME": ":memory:",
                "OPTIONS": {"init_command": "PRAGMA temp_store=MEMORY"},
            }
        },
        HAYSTACK_CONNECTIONS={"default": {"ENGINE": "haystack.backends.simple_backend.SimpleEngine"}},
        ROOT_URLCONF=f"{__package__}.urls",
        ALLOWED_HOSTS=["testserver"],
        STATIC_URL="/static/",
        SITE_ID=1,
        LANGUAGE_CODE="en-gb",
        TIME_ZONE="UTC",
        USE_TZ=True,
        SESSION_ENGINE="django.contrib.sessions.backends.signed_cookies",
        MIDDLEWARE=[
            "django.contrib.sessions.middleware.SessionMiddleware",
            "django.contrib.auth.middleware.AuthenticationMiddleware",
            "django.contrib.messages.middleware.MessageMiddleware",
            "oscar.apps.basket.middleware.BasketMiddleware",
        ],
        TEMPLATES=[
            {
                "BACKEND": "django.template.backends.django.DjangoTemplates",
                "APP_DIRS": True,
                "OPTIONS": {
                    "context_processors": [
                        "django.template.context_processors.request",
                        "django.contrib.auth.context_processors.auth",
                        "django.contrib.messages.context_processors.messages",
                        "oscar.core.context_processors.metadata",
                        "oscar.apps.search.context_processors.search_form",
                        "oscar.apps.communication.notifications.context_processors.notifications",
                    ],
                },
            }
        ],
        **{name: value for name, value in vars(defaults).items() if name.startswith("OSCAR_")},
    )
    django.setup()
    from django.contrib.auth import get_user_model
    from django.contrib.auth.signals import user_logged_in
    from django.core.management import call_command
    from django.db import connection
    from oscar.apps.basket.models import Basket
    from oscar.apps.customer.views import OrderHistoryView
    from oscar.apps.order.models import Order

    call_command("migrate", verbosity=0, interactive=False)
    # The test login must not write a last_login timestamp to the locked database.
    user_logged_in.disconnect(dispatch_uid="update_last_login")
    user_model = get_user_model()
    users = {name: user_model(username=name, password="!") for name in sorted({r["buyer"] for r in rows})}
    user_model.objects.bulk_create(list(users.values()))
    Basket.objects.bulk_create([Basket(owner=user) for user in users.values()])
    orders = []
    for row in rows:
        total = Decimal(row["pence"]).scaleb(-2)
        orders.append(
            Order(
                user=users[row["buyer"]],
                number=row["order"],
                date_placed=EPOCH + timedelta(minutes=row["minute"]),
                currency="GBP",
                total_incl_tax=total,
                total_excl_tax=total,
            )
        )
    Order.objects.bulk_create(orders)
    with connection.cursor() as cursor:
        cursor.execute("PRAGMA query_only=ON")
        if cursor.execute("PRAGMA query_only").fetchone() != (1,):
            raise RuntimeError("SQLite did not enter read-only mode")
    return Store(users, OrderHistoryView.paginate_by)

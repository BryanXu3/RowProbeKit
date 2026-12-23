"""Compare three ways to load the same order lines in a private Oscar test process."""

from contextlib import nullcontext
from dataclasses import dataclass, field

from . import native

ROUTES = {"original": "customer:order-list", "batched": "batched-orders", "lean": "lean-orders"}


@dataclass(frozen=True, slots=True)
class Page(native.Page):
    line_columns: tuple[str, ...]
    line_rows: tuple[tuple[str, int], ...] = field(repr=False)


class _Reads(native._Reads):
    def __init__(self, aliases):
        super().__init__()
        self.aliases = aliases
        self.line_columns = ()
        self.line_rows = []

    def __call__(self, execute, sql, params, many, context):
        previous = self.line_selects
        cursor = super().__call__(execute, sql, params, many, context)
        if self.line_selects != previous:
            columns = tuple(column[0] for column in cursor.description)
            if len(set(columns)) != len(columns) or (previous and columns != self.line_columns):
                raise RuntimeError("Ambiguous or inconsistent line projection")
            self.line_columns = columns
            order, quantity = columns.index("order_id"), columns.index("quantity")

            def record(_cursor, row):
                self.line_rows.append((self.aliases[row[order]], row[quantity]))
                return row

            cursor.row_factory = record
        return cursor


class Store:
    def __init__(self, shop, aliases):
        self._shop = shop
        self._aliases = aliases
        self.page_size = shop.page_size

    def client(self, buyer: str):
        return self._shop.client(buyer)

    def page(self, client, page: int = 1, *, method: str = "original", trace: bool = True) -> Page:
        from django.db import connection
        from django.urls import reverse

        url = reverse(ROUTES[method])
        reads = _Reads(self._aliases) if trace else None
        with connection.execute_wrapper(reads) if trace else nullcontext():
            response = client.get(url, {"page": page})
        html = response.content.decode(response.charset)
        if reads is None:
            return Page(html, response.status_code, 0, 0, 0, 0, (), (), ())
        if reads.delivered and not reads.line_rows:
            raise RuntimeError("Missing line fetches on a populated history page")
        return Page(
            html,
            response.status_code,
            reads.selects,
            reads.order_selects,
            reads.count_selects,
            reads.line_selects,
            tuple(reads.delivered),
            reads.line_columns,
            tuple(reads.line_rows),
        )


def open_store(rows: list[dict], quantities: dict[str, list[int]]) -> Store:
    """Add quantity-only fixtures to the native in-memory headers, then restore read-only mode."""
    if quantities.keys() != {row["order"] for row in rows} or any(
        not isinstance(items, list) or not items or any(type(n) is not int or n <= 0 for n in items)
        for items in quantities.values()
    ):
        raise ValueError("Every order needs a nonempty list of positive integer line quantities")
    shop = native.open_store(rows)
    from django.conf import settings
    from django.db import connection
    from oscar.apps.order.models import Line, Order

    if connection.vendor != "sqlite" or connection.settings_dict["NAME"] != ":memory:":
        raise RuntimeError("Expected the private SQLite memory store")
    aliases = dict(Order.objects.order_by().values_list("id", "number"))
    lines = [
        Line(
            order_id=pk,
            quantity=quantity,
            title="Local item",
            partner_sku="local",
            num_allocated=0,
            line_price_incl_tax=0,
            line_price_excl_tax=0,
            line_price_before_discounts_incl_tax=0,
            line_price_before_discounts_excl_tax=0,
            unit_price_incl_tax=0,
            unit_price_excl_tax=0,
        )
        for pk, alias in aliases.items()
        for quantity in quantities[alias]
    ]
    with connection.cursor() as cursor:
        if {path for _, _, path in cursor.execute("PRAGMA database_list")} != {""}:
            raise RuntimeError("Unexpected database file")
        if cursor.execute("PRAGMA query_only").fetchone() != (1,):
            raise RuntimeError("Expected the locked native store")
        try:
            cursor.execute("PRAGMA query_only=OFF")
            Line.objects.bulk_create(lines)
        finally:
            cursor.execute("PRAGMA query_only=ON")
            if cursor.execute("PRAGMA query_only").fetchone() != (1,):
                raise RuntimeError("Failed to restore read-only mode")
    # The process belongs to this one store. Install the test routes once, outside page timings.
    settings.ROOT_URLCONF = f"{__package__}.line_urls"
    return Store(shop, aliases)

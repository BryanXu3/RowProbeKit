"""Observe grouped line results in the private, read-only Oscar history store."""

from contextlib import nullcontext

from . import line_store, native

ROUTES = {method: f"{method}-orders" for method in ("sum", "count", "history")}


class _Reads(native._Reads):
    """Read the projection at execute time and record rows only as SQLite fetches them."""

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
                raise RuntimeError("Ambiguous or inconsistent rollup projection")
            self.line_columns = columns
            order, units = columns.index("order_id"), columns.index("units")

            def record(_cursor, row):
                self.line_rows.append((self.aliases[row[order]], row[units]))
                return row

            cursor.row_factory = record
        return cursor


class Store:
    def __init__(self, lines):
        self._lines = lines
        self.page_size = lines.page_size

    def client(self, buyer: str):
        return self._lines.client(buyer)

    def page(self, client, page: int = 1, *, method: str = "sum", trace: bool = True) -> line_store.Page:
        from django.db import connection
        from django.urls import reverse

        if method == "lean":
            return self._lines.page(client, page, method=method, trace=trace)
        url = reverse(ROUTES[method])
        reads = _Reads(self._lines._aliases) if trace else None
        with connection.execute_wrapper(reads) if trace else nullcontext():
            response = client.get(url, {"page": page})
        html = response.content.decode(response.charset)
        if reads is None:
            return line_store.Page(html, response.status_code, 0, 0, 0, 0, (), (), ())
        if reads.delivered and not reads.line_rows:
            raise RuntimeError("Missing rollup fetches on a populated history page")
        return line_store.Page(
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
    """Reuse the locked line fixtures and their aliases within one fresh Django process."""
    lines = line_store.open_store(rows, quantities)
    from django.conf import settings

    settings.ROOT_URLCONF = f"{__package__}.rollup_urls"
    return Store(lines)

"""Read actual pages on either side of a multi-line edit in isolated Odoo Sales."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_allocations.design import LEDGER as SEED  # noqa: E402
from integrations.odoo_allocations.native import TAX_FILES, seed  # noqa: E402
from integrations.odoo_sales.design import require, verify  # noqa: E402
from integrations.odoo_sales.native import (  # noqa: E402
    DATABASE,
    LINE_FIELDS,
    ORDER_FIELDS,
    cents,
    launch,
    rpc,
)
from integrations.odoo_snapshots.design import LEDGER, SOURCES  # noqa: E402


def observe(odoo, registry, backwards):
    from werkzeug.test import Client

    require(LEDGER["before"] == SEED, "The original quotation must match the pinned seed")
    uid, password, order_id, aliases, products, usd, tax = seed(odoo, registry, backwards)
    order = list(reversed(SOURCES)) if backwards else SOURCES
    require([aliases[k] for k in sorted(aliases)] == order, "Unexpected physical insertion order")
    ids = {s: k for k, s in aliases.items()}
    client = Client(odoo.http.root, use_cookies=False)
    login = rpc(client, "common", "authenticate", DATABASE, "rep", password, {})
    require(type(login) is int and login == uid, "Ordinary account login failed")
    calls = Counter(authenticate=1)
    steps = []
    units = set()

    def execute(model, method, args, **kwargs):
        calls[f"{model}.{method}"] += 1
        return rpc(client, "object", "execute_kw", DATABASE, uid, password, model, method, args, kwargs)

    def header():
        (item,) = execute("sale.order", "search_read", [[]], fields=ORDER_FIELDS)
        require(
            item["id"] == order_id
            and item["client_order_ref"] == "R01"
            and item["user_id"][0] == uid
            and item["state"] == "draft"
            and item["currency_id"][0] == usd
            and [aliases[k] for k in item["order_line"]] == SOURCES,
            "Unexpected quotation",
        )
        steps.append(
            {
                "quote": item["client_order_ref"],
                "net": cents(item["amount_untaxed"]),
                "tax": cents(item["amount_tax"]),
                "total": cents(item["amount_total"]),
            }
        )

    def page(offset=0, limit=None):
        rows = execute(
            "sale.order.line",
            "search_read",
            [[["order_id", "=", order_id]]],
            fields=[*LINE_FIELDS, "product_uom"],
            order="sequence asc, id asc",
            offset=offset,
            **({"limit": limit} if limit else {}),
        )
        require(
            [aliases[r["id"]] for r in rows] == SOURCES[offset:][:limit],
            "Unexpected offset or line order",
        )
        lines = []
        for row in rows:
            source = aliases[row["id"]]
            units.add(row["product_uom"][0])
            require(
                row["order_id"][0] == order_id
                and row["sequence"] == SOURCES.index(source) + 1
                and products[row["product_id"][0]] == source
                and row["tax_id"] == [tax]
                and len(units) == 1
                and all(row[k] == int(row[k]) for k in ("product_uom_qty", "discount")),
                "Unexpected line attributes",
            )
            lines.append(
                {
                    "source": source,
                    "quantity": int(row["product_uom_qty"]),
                    "unit_cents": cents(row["price_unit"]),
                    "discount_pct": int(row["discount"]),
                    "net": cents(row["price_subtotal"]),
                    "total": cents(row["price_total"]),
                }
            )
        steps.append({"offset": offset, "limit": limit, "lines": lines})

    def edit(edition):
        changes = []
        for source in order:
            item = LEDGER[edition][source]
            values = {
                "product_uom_qty": item["quantity"],
                "price_unit": item["unit_cents"] / 100,
                "discount": item["discount_pct"],
            }
            changes.append((1, ids[source], values))
        require(
            execute("sale.order", "write", [[order_id], {"order_line": changes}]) is True,
            "Quotation edit not acknowledged",
        )
        steps.append({"write": edition, "lines": order})

    header()
    page()
    for edition in ("after", "before"):
        page(0, 1)
        page(0, 2)
        edit(edition)
        page(1, 2)
        page(2, 1)
        header()
        page()
    require(steps[:2] == steps[-2:], "The quotation was not restored")
    return {
        "direction": "reverse" if backwards else "forward",
        "calls": dict(calls),
        "steps": steps,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--direction", choices=("forward", "reverse"), required=True)
    args = parser.parse_args()
    source = args.source.resolve()
    verify(source / "odoo", TAX_FILES)
    result = launch(source, args.work.resolve(), args.direction == "reverse", observer=observe)
    print(json.dumps(result, separators=(",", ":")))

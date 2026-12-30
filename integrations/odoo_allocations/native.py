"""Measure a discounted, taxed synthetic quotation in a fresh local Odoo Sales database."""

import argparse
import json
import secrets
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_allocations.design import LEDGER  # noqa: E402
from integrations.odoo_sales.design import require, verify  # noqa: E402
from integrations.odoo_sales.native import (  # noqa: E402
    DATABASE,
    LINE_FIELDS,
    ORDER_FIELDS,
    cents,
    launch,
    rpc,
)

TAX_FILES = {
    "addons/account/models/account_tax.py": "2322879db0d1dc7ff49cf6a1c193a27b5511047e683225fabaaba85597124624"
}


def seed(odoo, registry, backwards):
    with registry.cursor() as cursor:
        env = odoo.api.Environment(
            cursor, odoo.SUPERUSER_ID, {"no_reset_password": True, "tracking_disable": True}
        )
        require(not env["sale.order"].search_count([]), "Expected an empty Sales database")
        usd = env.ref("base.USD")
        env.company.tax_calculation_rounding_method = "round_per_line"
        require(
            env.company.currency_id == usd
            and usd.decimal_places == 2
            and env.company.tax_calculation_rounding_method == "round_per_line",
            "Expected per-line rounding in USD",
        )
        password = secrets.token_urlsafe(32)
        groups = [env.ref(g).id for g in ("base.group_user", "sales_team.group_sale_salesman")]
        account = env["res.users"].create(
            {"name": "Sales", "login": "rep", "password": password, "groups_id": [(6, 0, groups)]}
        )
        elevated = (
            "base.group_system",
            "sales_team.group_sale_salesman_all_leads",
            "account.group_account_invoice",
            "account.group_account_readonly",
        )
        require(
            account.id != odoo.SUPERUSER_ID
            and set(groups) <= set(account.groups_id.ids)
            and not any(env.ref(g) in account.groups_id for g in elevated),
            "Unexpected salesperson rights",
        )
        group = env["account.tax.group"].create({"name": "Example sales tax"})
        tax = env["account.tax"].create(
            {
                "name": "Example 10%",
                "amount_type": "percent",
                "type_tax_use": "sale",
                "amount": 10,
                "price_include_override": "tax_excluded",
                "tax_group_id": group.id,
            }
        )
        require(not tax.price_include and tax.amount == 10, "Expected one exclusive tax")
        partner = env["res.partner"].create({"name": "Example buyer"})
        products, details = {}, []
        for source in sorted(LEDGER, reverse=backwards):
            item = LEDGER[source]
            product = env["product.product"].create(
                {"name": f"Service {source}", "type": "service", "taxes_id": [(6, 0, [tax.id])]}
            )
            products[product.id] = source
            details.append(
                (
                    0,
                    0,
                    {
                        "sequence": list(LEDGER).index(source) + 1,
                        "product_id": product.id,
                        "product_uom_qty": item["quantity"],
                        "price_unit": item["unit_cents"] / 100,
                        "discount": item["discount_pct"],
                        "tax_id": [(6, 0, [tax.id])],
                    },
                )
            )
        order = env["sale.order"].create(
            {
                "partner_id": partner.id,
                "user_id": account.id,
                "client_order_ref": "R01",
                "order_line": details,
            }
        )
        lines = {line.id: products[line.product_id.id] for line in order.order_line}
        require(sorted(lines.values()) == sorted(LEDGER), "Unexpected seeded lines")
        cursor.commit()
        return account.id, password, order.id, lines, products, usd.id, tax.id


def observe(odoo, registry, backwards):
    from werkzeug.test import Client

    uid, password, order_id, aliases, products, usd_id, tax_id = seed(odoo, registry, backwards)
    client = Client(odoo.http.root, use_cookies=False)
    login = rpc(client, "common", "authenticate", DATABASE, "rep", password, {})
    require(type(login) is int and login == uid, "Salesperson login failed")
    counts = Counter(authenticate=1)

    def execute(model, method, args, **kwargs):
        counts[f"{model}.{method}"] += 1
        return rpc(client, "object", "execute_kw", DATABASE, uid, password, model, method, args, kwargs)

    def read():
        (order,) = execute("sale.order", "search_read", [[]], fields=ORDER_FIELDS)
        require(
            order["id"] == order_id
            and order["user_id"][0] == uid
            and order["client_order_ref"] == "R01"
            and order["state"] == "draft"
            and order["currency_id"][0] == usd_id
            and [aliases[k] for k in order["order_line"]] == list(LEDGER),
            "Unexpected quotation",
        )
        details = execute(
            "sale.order.line",
            "search_read",
            [[["order_id", "=", order_id]]],
            fields=LINE_FIELDS,
            order="id desc",
        )
        lines = []
        for detail in details:
            source = aliases[detail["id"]]
            item = LEDGER[source]
            require(
                detail["order_id"][0] == order_id
                and products[detail["product_id"][0]] == source
                and detail["sequence"] == list(LEDGER).index(source) + 1
                and detail["tax_id"] == [tax_id]
                and detail["product_uom_qty"] == item["quantity"]
                and detail["discount"] == item["discount_pct"],
                "Unexpected line attributes",
            )
            lines.append(
                {
                    "source": source,
                    "quantity": int(detail["product_uom_qty"]),
                    "unit": cents(detail["price_unit"]),
                    "discount": int(detail["discount"]),
                    "net": cents(detail["price_subtotal"]),
                    "total": cents(detail["price_total"]),
                }
            )
        return {
            "quote": order["client_order_ref"],
            "net": cents(order["amount_untaxed"]),
            "tax": cents(order["amount_tax"]),
            "total": cents(order["amount_total"]),
            "lines": lines,
        }

    baseline = read()
    line_id = next(k for k, name in aliases.items() if name == "A")
    edits = []
    for delta in (2, 1) if backwards else (1, 2):
        edit = {"delta": delta}
        for phase, change in (("changed", delta), ("restored", 0)):
            price = (LEDGER["A"]["unit_cents"] + change) / 100
            require(
                execute("sale.order.line", "write", [[line_id], {"price_unit": price}]) is True,
                "Unacknowledged price edit",
            )
            edit[phase] = read()
        require(edit["restored"] == baseline, "Price restoration did not reproduce the baseline")
        edits.append(edit)
    return {
        "direction": "reverse" if backwards else "forward",
        "calls": dict(counts),
        "baseline": baseline,
        "edits": edits,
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

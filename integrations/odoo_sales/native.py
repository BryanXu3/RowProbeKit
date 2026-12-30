"""Run one isolated Odoo Sales replay. No remote URL or existing cluster is accepted.

The temporary-cluster setup adapts BryanXu3/AccessRisk research/odoo_sales/native.py,
copyright (c) 2026 BryanXu3, MIT (see ../../LICENSE). No runtime dependency on that project.
"""

import argparse
import json
import os
import re
import secrets
import subprocess
import sys
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from xmlrpc import client as xml

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src")]

from integrations.odoo_sales.design import (  # noqa: E402
    EDITS,
    FILES,
    LEDGER,
    PAGE,
    PAGES,
    VISIBLE,
    require,
    verify,
)
from integrations.odoo_sales.writer import project  # noqa: E402

DATABASE = "row_sales"
ROLE = "row_reader"
RELEASE = "18.0-20261229"
ORDER_FIELDS = [
    "client_order_ref",
    "user_id",
    "order_line",
    "state",
    "currency_id",
    "amount_untaxed",
    "amount_tax",
    "amount_total",
]
LINE_FIELDS = [
    "order_id",
    "sequence",
    "product_id",
    "product_uom_qty",
    "price_unit",
    "discount",
    "tax_id",
    "price_subtotal",
    "price_total",
]


def cents(value):
    require(type(value) in (float, int), "Expected a monetary value")
    scaled = Decimal(str(value)) * 100
    require(scaled.is_finite() and scaled == scaled.to_integral_value(), "Expected exact cents")
    return int(scaled)


def seed(odoo, registry, backwards):
    with registry.cursor() as cursor:
        env = odoo.api.Environment(
            cursor, odoo.SUPERUSER_ID, {"no_reset_password": True, "tracking_disable": True}
        )
        require(not env["sale.order"].search_count([]), "Expected a fresh sales database")
        usd = env.ref("base.USD")
        require(env.company.currency_id == usd and usd.decimal_places == 2, "Expected USD")
        partner = env["res.partner"].create({"name": "Example buyer"})
        password = secrets.token_urlsafe(32)
        groups = [env.ref(g).id for g in ("base.group_user", "sales_team.group_sale_salesman")]
        accounts = {}
        for label in ("self", "peer"):
            fields = {"name": label, "login": label, "groups_id": [(6, 0, groups)]}
            if label == "self":
                fields["password"] = password
            account = env["res.users"].create(fields)
            require(
                account.id != odoo.SUPERUSER_ID
                and set(groups) <= set(account.groups_id.ids)
                and not any(
                    env.ref(g) in account.groups_id
                    for g in (
                        "base.group_system",
                        "sales_team.group_sale_salesman_all_leads",
                        "account.group_account_invoice",
                        "account.group_account_readonly",
                    )
                ),
                "Unexpected rights on fixture account",
            )
            accounts[label] = account.id
        products = [
            env["product.product"]
            .create(
                {
                    "name": f"Fixture service {i}",
                    "type": "service",
                    "taxes_id": [(5, 0, 0)],
                }
            )
            .id
            for i in (1, 2, 3)
        ]
        orders, lines = {}, {}
        for key in sorted(LEDGER, reverse=backwards):
            item = LEDGER[key]
            owner = accounts[item["owner"]]
            order = env["sale.order"].create(
                {
                    "partner_id": partner.id,
                    "user_id": owner,
                    "client_order_ref": key,
                    "order_line": [
                        (
                            0,
                            0,
                            {
                                "sequence": i,
                                "product_id": products[i - 1],
                                "product_uom_qty": qty,
                                "price_unit": unit / 100,
                                "discount": 0,
                                "tax_id": [(5, 0, 0)],
                            },
                        )
                        for i, (qty, unit) in enumerate(item["lines"].values(), 1)
                    ],
                }
            )
            require(
                order.user_id.id == owner
                and order.state == "draft"
                and order.currency_id == usd
                and [line.sequence for line in order.order_line] == [1, 2, 3],
                "Seed inventory mismatch",
            )
            orders[order.id] = key
            for line in order.order_line:
                lines[line.id] = f"{key}-{line.sequence}"
        require((len(orders), len(lines)) == (14, 42), "Incomplete seed")
        cursor.commit()
        return accounts["self"], password, orders, lines, products, usd.id


def rpc(client, service, method, *args):
    response = client.post(
        "/xmlrpc/2/" + service, data=xml.dumps(args, methodname=method), content_type="text/xml"
    )
    require(response.status_code == 200, "RPC transport failed")
    try:
        return xml.loads(response.data)[0][0]
    except xml.Fault as fault:
        raise RuntimeError(f"Unexpected Odoo RPC fault {fault.faultCode}") from None


def observe(odoo, registry, backwards):
    from werkzeug.test import Client

    uid, password, orders, lines, products, usd = seed(odoo, registry, backwards)
    client = Client(odoo.http.root, use_cookies=False)
    counts = Counter()
    login = rpc(client, "common", "authenticate", DATABASE, "self", password, {})
    require(type(login) is int and login == uid, "Ordinary account login failed")
    counts["authenticate"] += 1

    def execute(model, method, args, **kwargs):
        counts[f"{model}.{method}"] += 1
        return rpc(client, "object", "execute_kw", DATABASE, uid, password, model, method, args, kwargs)

    def read_page(number):
        raw = execute(
            "sale.order",
            "search_read",
            [[]],
            fields=ORDER_FIELDS,
            order="client_order_ref asc, id asc",
            offset=(number - 1) * PAGE,
            limit=PAGE,
        )
        labels, entries = [], []
        for row in raw:
            key = orders[row["id"]]
            require(
                row["client_order_ref"] == key
                and row["user_id"][0] == uid
                and row["state"] == "draft"
                and row["currency_id"][0] == usd
                and cents(row["amount_tax"]) == 0
                and cents(row["amount_untaxed"]) == cents(row["amount_total"]),
                "Unexpected quotation or tax",
            )
            labels.append(
                {
                    "id": key,
                    "cents": cents(row["amount_total"]),
                    "lines": [lines[i] for i in row["order_line"]],
                }
            )
        require([item["id"] for item in labels] == PAGES[number - 1], "Unexpected page membership")
        if raw:
            detail = execute(
                "sale.order.line",
                "search_read",
                [[["order_id", "in", [row["id"] for row in raw]]]],
                fields=LINE_FIELDS,
                order="id desc",
            )
            for row in detail:
                slot = row["sequence"]
                qty = row["product_uom_qty"]
                require(
                    type(slot) is int
                    and 1 <= slot <= 3
                    and products[slot - 1] == row["product_id"][0]
                    and type(qty) in (int, float)
                    and int(qty) == qty
                    and row["discount"] == 0
                    and row["tax_id"] == [],
                    "Unexpected order detail",
                )
                entries.append(
                    {
                        "id": lines[row["id"]],
                        "parent": orders[row["order_id"][0]],
                        "slot": slot,
                        "qty": int(qty),
                        "unit": cents(row["price_unit"]),
                        "subtotal": cents(row["price_subtotal"]),
                        "cents": cents(row["price_total"]),
                    }
                )
        return {
            "page": number,
            "orders": labels,
            "lines": entries,
            "writers": project(labels, entries) if labels else {},
        }

    baseline = [read_page(i) for i in (1, 2, 3, 4)]
    edits = []
    ids = {alias: rid for rid, alias in lines.items()}
    for key in reversed(EDITS) if backwards else EDITS:
        label = key.split("-")[0]
        page = VISIBLE.index(label) // PAGE + 1
        unit = LEDGER[label]["lines"][key][1]
        event = {"edit": key}
        for phase, amount in (("changed", unit + 1), ("restored", unit)):
            require(
                execute("sale.order.line", "write", [[ids[key]], {"price_unit": amount / 100}]) is True,
                "Edit not acknowledged",
            )
            event[phase] = read_page(page)
        require(event["restored"] == baseline[page - 1], "Order did not return to baseline")
        edits.append(event)
    return {
        "direction": "reverse" if backwards else "forward",
        "calls": dict(counts),
        "baseline": baseline,
        "edits": edits,
    }


def measure(source, folder, home, backwards, observer=observe):
    sys.path.insert(0, str(source))
    import odoo
    from odoo.service.server import load_server_wide_modules

    require(Path(odoo.__file__).resolve().parent == source / "odoo", "Unexpected Odoo import")
    require(odoo.release.version == RELEASE, "Unexpected Sales build")
    odoo.tools.config.parse_config(
        [
            "-d",
            DATABASE,
            "-r",
            ROLE,
            "--db_host",
            str(folder),
            "--data-dir",
            str(home),
            "--no-http",
            "--log-level=error",
            f"--db-filter=^{DATABASE}$",
        ]
    )
    odoo.netsvc.init_logger()
    load_server_wide_modules()
    try:
        return observer(odoo, odoo.modules.registry.Registry(DATABASE), backwards)
    finally:
        odoo.sql_db.close_all()


def launch(source, work, backwards, *, observer=observe):
    """Run one Sales fixture against a new local cluster and stop it after observation."""
    verify(source / "odoo", FILES)
    require(
        subprocess.check_output(["postgres", "-V"], text=True).strip() == "postgres (PostgreSQL) 17.12",
        "Expected PostgreSQL 17.12",
    )
    with tempfile.TemporaryDirectory(dir=work, prefix="rp-") as temp:
        folder = Path(temp)
        require(
            len(os.fsencode(temp)) < 82 and re.fullmatch(r"[/a-zA-Z0-9_.-]+", temp),
            "Use a short, plain work path",
        )
        home, db = folder / "home", folder / "pg"
        home.mkdir()
        os.environ.clear()
        os.environ.update(
            {
                "HOME": str(home),
                "ODOO_RC": str(home / ".odoorc"),
                "PATH": EXEC_PATH,
                "TMPDIR": temp,
                "PYTHONDONTWRITEBYTECODE": "1",
                "LANG": "C",
                "TZ": "UTC",
            }
        )
        tempfile.tempdir = temp

        def command(*args):
            subprocess.run(args, check=True, stdout=subprocess.DEVNULL, cwd=folder)

        command("initdb", "-D", db, "-A", "trust", "-U", "fixture_owner", "--locale=C", "-E", "UTF8")
        try:
            command("pg_ctl", "-D", db, "-l", folder / "pg.log", "-o", f"-h '' -k {folder}", "-w", "start")
            command("createuser", "-h", folder, "-U", "fixture_owner", "-D", "-S", "-R", ROLE)
            command("createdb", "-h", folder, "-U", "fixture_owner", "-O", ROLE, DATABASE)
            subprocess.run(
                [
                    sys.executable,
                    "-sB",
                    "-m",
                    "odoo",
                    "-d",
                    DATABASE,
                    "-r",
                    ROLE,
                    "--db_host",
                    folder,
                    "--data-dir",
                    home,
                    "--no-http",
                    "--stop-after-init",
                    "--without-demo=all",
                    "-i",
                    "sale",
                    "--log-level=error",
                ],
                cwd=source,
                check=True,
                stdout=subprocess.DEVNULL,
            )
            return measure(source, folder, home, backwards, observer)
        finally:
            if (db / "postmaster.pid").exists():
                command("pg_ctl", "-D", db, "-m", "fast", "-w", "stop")


EXEC_PATH = os.environ["PATH"]

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--direction", choices=("forward", "reverse"), required=True)
    args = parser.parse_args()
    result = launch(args.source.resolve(), args.work.resolve(), args.direction == "reverse")
    print(json.dumps(result, separators=(",", ":")))

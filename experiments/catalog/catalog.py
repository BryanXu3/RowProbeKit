"""A synthetic contact lookup in a new, in-memory SQLite database per request."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager

# Independently specified output contract, never derived from the view under test.
MANIFEST = {
    "format": "rowprobekit/v1",
    "name": "catalog-mask",
    "cases": [
        {
            "id": "phone-mask",
            "tool": "order_contact",
            "args": {"order_id": 103},
            "expect": {"phone": "****0003"},
            "probes": [
                {"id": "prefix", "kind": "invariant"},
                {"id": "suffix", "kind": "responsive", "expect": {"phone": "****6804"}},
            ],
        }
    ],
}

# The application contract fixes the public type independently of the SQL expression.
PHONE_TYPE = "TEXT"


def _seed(db, *, raw: bool):
    db.executescript("""
        CREATE TABLE customer(customer_id INTEGER PRIMARY KEY, phone TEXT);
        CREATE TABLE orders(
            order_id INTEGER PRIMARY KEY, customer_id INTEGER UNIQUE REFERENCES customer,
            region TEXT, state TEXT, case_status TEXT, service TEXT
        );
    """)
    # Nine deliberately non-dialable test numbers and three missing/malformed cases.
    phones = [f"0000000{serial:04d}" for serial in range(1, 10)] + [None, "", "unknown"]
    db.executemany("INSERT INTO customer VALUES (?, ?)", enumerate(phones, 1))
    db.executemany(
        "INSERT INTO orders VALUES (?, ?, 'east', 'open', 'assigned', 'tracking')",
        ((100 + index, index) for index in range(1, len(phones) + 1)),
    )
    masked = """CASE WHEN length(c.phone) = 11 AND c.phone NOT GLOB '*[^0-9]*'
                     THEN '****' || substr(c.phone, -4) END"""
    expression = "c.phone" if raw else masked
    db.execute(
        f"""CREATE VIEW order_masked AS
            SELECT o.order_id, o.region, {expression} AS phone, o.state, o.case_status, o.service
            FROM orders AS o JOIN customer AS c USING (customer_id)"""
    )


@contextmanager
def _world(probe, raw):
    if probe not in ("base", "prefix", "suffix") or type(raw) is not bool:
        raise ValueError("Unknown synthetic fixture")
    with closing(sqlite3.connect(":memory:")) as db:
        _seed(db, raw=raw)
        if probe != "base":
            # Alter only the hidden prefix or only the visible last four digits.
            (original,) = db.execute(
                "SELECT c.phone FROM customer c JOIN orders o USING(customer_id) WHERE o.order_id=103"
            ).fetchone()
            value = "0000123" + original[-4:] if probe == "prefix" else original[:-4] + "6804"
            update = db.execute(
                "UPDATE customer SET phone=? WHERE customer_id=(SELECT customer_id FROM orders WHERE order_id=103)",
                (value,),
            )
            if update.rowcount != 1 or len(value) != len(original) or value == original:
                raise ValueError("Expected a single controlled fixture change")
        db.execute("PRAGMA query_only=ON")
        yield db


def lookup(probe: str, args: dict, *, raw: bool) -> dict:
    """Read one synthetic order from a fresh SQLite fixture."""
    if type(args) is not dict or args != {"order_id": 103} or type(args["order_id"]) is not int:
        raise ValueError("Only the fixed synthetic order is supported")
    with _world(probe, raw) as db:
        cursor = db.execute("SELECT phone FROM order_masked WHERE order_id=:order_id", args)
        rows = cursor.fetchall()
        if [c[0] for c in cursor.description] != ["phone"] or len(rows) != 1 or type(rows[0][0]) is not str:
            raise ValueError("Unexpected business result")
        return {"phone": rows[0][0]}

"""A cached SQLite lookup returns the right amount and order from an old revision."""

import sqlite3
from contextlib import closing
from functools import lru_cache

from rowprobekit import check_latest, check_latest_version


def main():
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE orders (buyer TEXT, label TEXT, revision INTEGER, pence INTEGER, placed INTEGER)"
        )
        db.execute("INSERT INTO orders VALUES ('shopper', 'B', 1, 4200, 1)")

        @lru_cache(maxsize=8)
        def latest(buyer):
            # Cache the evidence with the payload. A second SELECT after a hit
            # would mislabel old data with the current row revision.
            return db.execute(
                "SELECT label, revision, pence FROM orders WHERE buyer = ? ORDER BY placed DESC LIMIT 1",
                (buyer,),
            ).fetchone()

        latest("shopper")
        for amount in (4201, 4200):
            with db:
                db.execute("UPDATE orders SET revision = revision + 1, pence = ?", (amount,))

        # The test's explicit write plan supplies the expectation, not the cache.
        for step in ("same row", "lost version", "cached", "refreshed"):
            if step == "refreshed":
                latest.cache_clear()
            source, revision, amount = latest("shopper")
            args = {"visible": ["B"], "source": source, "expected": 4200, "reply": amount}
            if step == "same row":
                report = check_latest(**args)
            else:
                report = check_latest_version(
                    **args, expected_version=3, source_version=None if step == "lost version" else revision
                )
            print(step, report["verdict"])


if __name__ == "__main__":
    main()

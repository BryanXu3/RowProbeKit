"""Replay the catalog experiment and print a value-free comparison."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from rowprobekit import capture, compare, ok

if __package__:
    from . import catalog
else:
    import catalog

SNAPSHOT = Path(__file__).with_name("results.json")


def _profile(raw):
    with catalog._world("base", raw) as db:
        # Compare the selected values with base rows without using the view's expression.
        rows = db.execute("""
            SELECT v.phone, c.phone FROM order_masked v
            JOIN orders o USING (order_id) JOIN customer c USING (customer_id)
        """)
        valid = [
            (value, number)
            for value, number in rows
            if number and len(number) == 11 and number.isascii() and number.isdecimal()
        ]
        names = [item[0] for item in db.execute("SELECT * FROM order_masked LIMIT 0").description]
        declared = {col[1]: col[2] for col in db.execute("PRAGMA table_xinfo(order_masked)")}
        (runtime,) = db.execute("SELECT typeof(phone) FROM order_masked WHERE order_id=103").fetchone()
    return {
        "view_columns": names,
        "action_width": len(names),
        "catalog_type": catalog.PHONE_TYPE,
        "sqlite_declaration": declared["phone"] or None,
        "sqlite_typeof": runtime,
        "valid_rows": len(valid),
        "mask_matches": sum(value == "****" + number[-4:] for value, number in valid),
        "plain_matches": sum(value == number for value, number in valid),
    }


def _record(*, raw):
    def run(case, probe, tool, args):
        if (case, tool) != ("phone-mask", "order_contact"):
            raise ValueError("Unknown catalog request")
        return ok(catalog.lookup(probe, args, raw=raw))

    return capture(catalog.MANIFEST, "plain" if raw else "masked", run)


def study():
    report = compare(catalog.MANIFEST, _record(raw=False), _record(raw=True))
    item = report["cases"][0]
    return {
        "fixture": "synthetic-sqlite-v1",
        "contract_sha256": report["contract_sha256"],
        "masked": _profile(False),
        "plain": _profile(True),
        "comparison": {
            "before": item["before"]["verdict"],
            "after": item["after"]["verdict"],
            "transition": item["transition"],
            "baseline_calls": report["summary"]["baseline_calls"],
            "candidate_calls": report["summary"]["candidate_calls"],
            "findings": item["after"]["findings"],
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Check the grouped local result")
    args = parser.parse_args()
    text = json.dumps(study(), sort_keys=True, indent=2) + "\n"
    if args.check:
        if text.encode() != SNAPSHOT.read_bytes():
            parser.error("Catalog replay differs from results.json")
        print("OK. Reproduced the catalog change and all three paired checks.")
    else:
        print(text, end="")


if __name__ == "__main__":
    main()

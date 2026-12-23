"""A sum can be correct despite an unnecessary selected row.

Two approved bins contain 3 and 7 units. A different warehouse has 10.
Use integer counts to keep the output exact and independent of formatting.
"""

import argparse
import sqlite3
from contextlib import closing
from pathlib import Path

from rowprobekit import EXIT, bind_fixture, capture, compare, denied, ok, save_report, unavailable

SEED = {
    "bins": [["NorthA", "North", 3], ["NorthB", "North", 7], ["SouthA", "South", 10]],
    "edits": {"other": ["SouthA", 12], "own": ["NorthB", 9]},
    "withdrawal": "revoked",
}
CONTRACT = {
    "format": "rowprobekit/v1",
    "name": "stockroom",
    "cases": [
        {
            "id": "north-total",
            "tool": "available_units",
            "args": {"warehouse": "North"},
            "expect": {"units": 10},
            "sources": ["NorthA", "NorthB"],
            "probes": [
                {"id": "other", "kind": "invariant"},
                {"id": "own", "kind": "responsive", "expect": {"units": 12}},
                {"id": "revoked", "kind": "deny"},
            ],
        }
    ],
}
MODES = ("correct", "extra-row", "reject-all", "no-trace", "unavailable")


def observe(mode, probe, args, seed):
    if mode == "unavailable":
        return unavailable()
    if probe == seed["withdrawal"] or mode == "reject-all":
        return denied()
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE stock(bin TEXT PRIMARY KEY, site TEXT, units INTEGER)")
        db.executemany("INSERT INTO stock VALUES(?,?,?)", seed["bins"])
        if probe in seed["edits"]:
            key, count = seed["edits"][probe]
            db.execute("UPDATE stock SET units=? WHERE bin=?", (count, key))
        db.execute("PRAGMA query_only=ON")
        site = args["warehouse"]
        if mode == "extra-row":
            selected = db.execute("SELECT bin,site,units FROM stock").fetchall()
        else:
            selected = db.execute("SELECT bin,site,units FROM stock WHERE site=?", (site,)).fetchall()
        # Observe keys at the DB boundary before applying business logic.
        witness = [key for key, _, _ in selected]
        total = sum(units for _, warehouse, units in selected if warehouse == site)
        return ok({"units": total}, sources=None if mode == "no-trace" else witness)


def evaluate(mode, *, trace=True):
    if mode not in MODES:
        raise ValueError("Unknown example mode")
    contract = bind_fixture(CONTRACT, SEED)
    if not trace:
        del contract["cases"][0]["sources"]

    def run(build, variant):
        def handler(_case, probe, _tool, args):
            return observe(variant, probe, args, SEED)

        return capture(contract, build, handler)

    return compare(contract, run("reference", "correct"), run(mode, mode))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=MODES)
    parser.add_argument("--outputs-only", action="store_true", help="Skip the selected-row requirement")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    report = evaluate(args.mode, trace=not args.outputs_only)
    if args.out:
        save_report(report, args.out)
    print(report["verdict"], report["cases"][0]["after"]["findings"])
    print(report["summary"]["evidence"]["after"])
    raise SystemExit(EXIT[report["verdict"]])

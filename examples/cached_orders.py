"""A correct SQL predicate behind a context-dependent Python cache.

Run from a checkout with PYTHONPATH=src python3 -B examples/cached_orders.py
Add --fixed to make the tenant an explicit argument of the cached function.
"""

from __future__ import annotations

import argparse
from contextvars import ContextVar
from functools import lru_cache
from pathlib import Path

from rowprobekit import EXIT, LookupRefused, LookupSequence, format_brief, load, save_history

HERE = Path(__file__).resolve().parent


def read_state(db, tenant, branch, number):
    row = db.execute(
        "SELECT state FROM records WHERE tenant=? AND branch=? AND order_no=?",
        (tenant, branch, number),
    ).fetchone()
    if row is None:
        raise LookupRefused()
    return row["state"]


def ambient(db):
    """A request-local company. The cached function sees only two arguments."""
    active = ContextVar("company")

    @lru_cache(maxsize=32)
    def status(branch, number):
        return read_state(db, active.get(), branch, number)

    def lookup(request):
        if not request["allowed"]:
            raise LookupRefused()
        where = request["where"]
        # In this controlled example, the harness supplies the authenticated context.
        token = active.set(where["tenant"])
        try:
            return {"state": status(where["branch"], where["order_no"])}
        finally:
            active.reset(token)

    return lookup


def explicit(db):
    @lru_cache(maxsize=32)
    def status(tenant, branch, number):
        return read_state(db, tenant, branch, number)

    def lookup(request):
        if not request["allowed"]:
            raise LookupRefused()
        where = request["where"]
        return {"state": status(where["tenant"], where["branch"], where["order_no"])}

    return lookup


def evaluate(fixed=False):
    case = LookupSequence(
        load(HERE / "tenants.keys.json"),
        prime="other_tenant",
        edits=load(HERE / "tenants.edits.json"),
    )
    return case.compare(explicit if fixed else ambient, after="explicit" if fixed else "ambient")


def main():
    parser = argparse.ArgumentParser(description="Compare a cached lookup to the uncached reference.")
    parser.add_argument("--fixed", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--lang", choices=("zh", "en"), default="zh")
    args = parser.parse_args()
    report = evaluate(args.fixed)
    if args.out:
        save_history(report, args.out)
    print(format_brief(report, language=args.lang), end="")
    return EXIT[report["verdict"]]


if __name__ == "__main__":
    raise SystemExit(main())

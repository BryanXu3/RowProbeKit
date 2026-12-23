"""A deterministic two-customer SQLite store, including deliberately faulty releases.

All descriptions and previews here are synthetic. Raw capture data belongs only
to this example. The normal report writer only sees compare()'s structural data.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from functools import partial
from pathlib import Path

from .engine import compare
from .output import _html, _write, documents
from .record import capture, denied, ok
from .spec import SPEC, Obj, canonical, require

BUILDS = ("v1", "v2", "v2-fixed")
# Written independently of the SQL. The field to return, legitimate value and
# changed value are explicit. The source requirement is opt-in per case.
CASES = (
    ("same-answer", "tier", "A", "B", False),
    ("silent-read", "tier", "A", "B", True),
    ("mask", "phone", "****0173", "****0086", False),
    ("frozen", "tier", "A", "B", False),
    ("revoked", "tier", "A", "B", True),
    ("no-witness", "tier", "A", "B", True),
    ("clean", "tier", "A", "B", True),
)


def contract() -> Obj:
    rows = []
    for case, field, expected, updated, audited in CASES:
        rows.append(
            {
                "id": case,
                "tool": "contact" if field == "phone" else "membership",
                "args": {"order": "O17"},
                "expect": {field: expected},
                **({"sources": ["buyer"]} if audited else {}),
                "probes": [
                    {"id": "prefix" if field == "phone" else "neighbor", "kind": "invariant"},
                    {
                        "id": "suffix" if field == "phone" else "buyer",
                        "kind": "responsive",
                        "expect": {field: updated},
                    },
                    {"id": "cutoff", "kind": "deny"},
                ],
            }
        )
    return {"format": SPEC, "name": "order-desk", "cases": rows}


def _seed(db: sqlite3.Connection, probe: str) -> None:
    db.executescript("""
        CREATE TABLE customer (id TEXT PRIMARY KEY, tier TEXT, phone TEXT UNIQUE);
        CREATE TABLE sale (id TEXT PRIMARY KEY, buyer TEXT, old_suffix TEXT, active INTEGER);
        INSERT INTO customer VALUES ('buyer', 'A', '00000000173'), ('other', 'A', '00000000204');
        INSERT INTO sale VALUES ('O17', 'buyer', '0204', 1);
    """)
    if probe in ("buyer", "neighbor"):
        key = "buyer" if probe == "buyer" else "other"
        db.execute("UPDATE customer SET tier='B' WHERE id=?", (key,))
    elif probe in ("suffix", "prefix"):
        key = "00000000086" if probe == "suffix" else "00001230173"
        db.execute("UPDATE customer SET phone=? WHERE id='buyer'", (key,))
    elif probe == "cutoff":
        db.execute("UPDATE sale SET active=0")
    elif probe != "base":
        raise ValueError("Unknown world")
    db.commit()
    db.execute("PRAGMA query_only=ON")


def invoke(case: str, probe: str, tool: str, args: Obj, *, build: str) -> Obj:
    """Evaluate a fresh read-only order lookup, never returning the customer id."""
    require(build in BUILDS, "Unknown demo build")
    bug = case if build == "v2" else ""
    with closing(sqlite3.connect(":memory:")) as db:
        _seed(db, probe)
        buyer, old_suffix, active = db.execute(
            "SELECT buyer, old_suffix, active FROM sale WHERE id=?", (args["order"],)
        ).fetchone()
        if not active and bug != "revoked":
            return denied()

        # The fixture records the keys returned by the SELECT, independently
        # of the business fields that will be visible to the application.
        audit: list[str] = []

        def read(sql: str, params: tuple) -> list[tuple]:
            rows = db.execute(sql, params).fetchall()
            audit.extend(key for key, _ in rows)
            return rows

        if tool == "contact":
            _, raw = read("SELECT id,phone FROM customer WHERE id=?", (buyer,))[0]
            return ok({"phone": raw if bug == "mask" else "****" + raw[-4:]})
        if bug == "same-answer":
            rows = read("SELECT id,tier FROM customer WHERE substr(phone,-4)=?", (old_suffix,))
        elif bug == "silent-read":
            rows = read("SELECT id,tier FROM customer ORDER BY id=?", ("other",))
        elif build != "v1" and case == "clean":
            rows = read(
                "SELECT c.id,c.tier FROM customer AS c JOIN sale AS s ON c.id=s.buyer WHERE s.id=?",
                (args["order"],),
            )
        else:
            rows = read("SELECT id,tier FROM customer WHERE id=?", (buyer,))
        tier = "A" if bug == "frozen" else rows[0][1]
        watched = case in {"silent-read", "revoked", "no-witness", "clean"}
        witness = sorted(set(audit)) if watched and bug != "no-witness" else None
        return ok({"tier": tier}, sources=witness)


def runs() -> tuple[Obj, list[Obj]]:
    spec = contract()
    return spec, [capture(spec, build, partial(invoke, build=build)) for build in BUILDS]


def _demonstration(spec: Obj, captures: list[Obj]) -> Obj:
    """Render only pre-agreed example labels. No payload-to-report path for user reports."""
    # Expectations are frozen independently of the reference implementation.
    expected = {}
    for case in spec["cases"]:
        labels = {}
        for probe in [{"id": "base", "kind": "base"}, *case["probes"]]:
            predicted = probe.get("expect", case["expect"])
            labels[probe["id"]] = "denied" if probe["kind"] == "deny" else next(iter(predicted.values()))
        expected[case["id"]] = labels
    snapshots = []
    for run in captures:
        table = {}
        for event in run["events"]:
            if event["attempt"] != 1:
                continue
            row = event["result"]
            show = "denied"
            if row["status"] == "ok":
                if "tier" in row["data"]:
                    show = row["data"]["tier"]
                else:
                    phone = row["data"]["phone"]
                    show = phone if phone.startswith("****") else "unmasked"
            require(
                show in ("A", "B", "denied", "****0173", "****0086", "unmasked"), "Review demo vocabulary"
            )
            table.setdefault(event["case"], {})[event["probe"]] = show
        snapshots.append(table)
    return {
        "reports": [compare(spec, captures[0], runspec) for runspec in captures[1:]],
        "sample": snapshots,
        "expected": expected,
    }


def demo(out_dir: str | Path, *, fixtures: bool = True) -> Path:
    root = Path(out_dir)
    spec, captures = runs()
    bundle = _demonstration(spec, captures)
    current, repaired = bundle["reports"]
    require(current["verdict"] == "fail" and repaired["verdict"] == "pass", "Demo expectations changed")
    files = documents(current)
    files["index.html"] = _html(bundle)
    files["fixed.json"] = json.dumps(repaired, indent=2) + "\n"
    files["fixed.xml"] = documents(repaired)["junit.xml"]
    if fixtures:
        files["contract.json"] = canonical(spec).decode("utf-8") + "\n"
        files.update({run["build"] + ".json": canonical(run).decode("utf-8") + "\n" for run in captures})
    _write(root, files)
    return root / "index.html"

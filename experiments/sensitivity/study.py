"""Sensitivity of a read-only order lookup to row order, edits and weights."""

import argparse
import hashlib
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from fractions import Fraction
from pathlib import Path

from rowprobekit import capture, compare, ok

SEED = Path(__file__).resolve().parents[1] / "retail" / "seed.json"
SEED_SHA256 = "f43eb9eb358dffd5ec229f8a9f61637938f60d72b33cf50b5135144952b7c7ff"
EDITS = ("B.status", "C.status", "B.user_id", "C.user_id")
METHODS = ("snapshot", "output", "source")
KINDS = {"normal": "correct", "same": "last", "different": "last", "collision": "collision"}
OWN = "WHERE order_id = :order_id AND user_id = :user_id"
LAST = "ORDER BY rowid DESC LIMIT 1"
SQL = {
    "correct": OWN,
    "last": LAST,
    "collision": f"WHERE status = (SELECT status FROM orders {OWN}) {LAST}",
}


def fixtures():
    raw = SEED.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SEED_SHA256:
        raise ValueError("Unexpected retail seed. Check the study plan before re-running.")
    seed = json.loads(raw)
    buckets = defaultdict(list)
    for pair in sorted(seed["pairs"], key=lambda item: item["id"]):
        buckets[pair["orders"][0]["status"]].append(pair)
    result = {}
    for bucket in buckets.values():
        for i, pair in enumerate(bucket):
            a, b = pair["orders"]
            c = bucket[(i + 1) % len(bucket)]["orders"][0]
            alternate = bucket[(i + 2) % len(bucket)]["orders"][0]["user_id"]
            result[pair["id"]] = {
                "rows": {"A": a, "B": b, "C": c},
                "alternate": alternate,
                "kind": KINDS[pair["group"]],
            }
    states = seed["states"]
    return result, dict(zip(states, states[1:] + states[:1], strict=True))


def query(rows, kind, args):
    """Record the row returned by SQLite, not all rows consulted by its plan."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE orders(order_id TEXT PRIMARY KEY, user_id TEXT, status TEXT)")
        keys = {}
        for row in rows:
            cursor = db.execute("INSERT INTO orders VALUES (:order_id, :user_id, :status)", row)
            keys[cursor.lastrowid] = row["order_id"]
        db.execute("PRAGMA query_only = ON")
        [(row_id, status)] = db.execute("SELECT rowid, status FROM orders " + SQL[kind], args)
    return ok({"status": status}, sources=[keys[row_id]])


def sample(items, successor, order, edit, candidate):
    def handler(case, probe, tool, args):
        item = items[case]
        rows = {role: dict(item["rows"][role]) for role in order}
        if probe != "base":
            role, field = ("A.status" if probe == "own" else edit).split(".")
            row = rows[role]
            row[field] = successor[row[field]] if field == "status" else item["alternate"]
        return query(rows.values(), item["kind"] if candidate else "correct", args)

    return handler


def contract(items, successor, traced):
    cases = []
    for key, item in items.items():
        a = item["rows"]["A"]
        case = {
            "id": key,
            "tool": "get_order_status",
            "args": {"user_id": a["user_id"], "order_id": a["order_id"]},
            "expect": {"status": a["status"]},
            "probes": [
                {"id": "other", "kind": "invariant"},
                {"id": "own", "kind": "responsive", "expect": {"status": successor[a["status"]]}},
            ],
        }
        if traced:
            case["sources"] = [a["order_id"]]
        cases.append(case)
    return {"format": "rowprobekit/v1", "name": "sensitivity", "cases": cases}


def observations(run):
    """Require two complete identical observations before projecting any data."""
    repeats = defaultdict(list)
    for event in run["events"]:
        repeats[event["case"], event["probe"]].append(event["result"])
    by_case = defaultdict(dict)
    for (case, probe), results in repeats.items():
        if len(results) != 2 or results[0] != results[1] or len(results[0].get("sources", [])) != 1:
            raise RuntimeError("Unstable observation or missing row evidence")
        by_case[case][probe] = results[0]
    return by_case


def checks(spec, left, right):
    verdicts = {}
    for case in compare(spec, left, right)["cases"]:
        if case["before"]["verdict"] != "pass" or case["after"]["verdict"] == "review":
            raise RuntimeError("Unexpected baseline or incomplete run")
        verdicts[case["id"]] = case["after"]["verdict"] == "fail"
    return verdicts


def measure(items, successor, order, edit):
    traced = contract(items, successor, True)
    plain = contract(items, successor, False)
    left = capture(traced, "reference", sample(items, successor, order, edit, False))
    right = capture(traced, "candidate", sample(items, successor, order, edit, True))
    old, new = observations(left), observations(right)
    source = checks(traced, left, right)

    # Replay identical observed business values, withholding only the row token.
    def project(name, records):
        return capture(plain, name, lambda key, probe, *_: ok(records[key][probe]["data"]))

    output = checks(plain, project("reference", old), project("candidate", new))
    rows = []
    for key, item in items.items():
        a = item["rows"]["A"]
        seen = new[key]
        base = seen["base"]["data"]
        wrong = {p for p, r in seen.items() if r["sources"] != [a["order_id"]]}
        if item["kind"] == "correct" and (wrong or output[key] or source[key]):
            raise RuntimeError("The unmodified query failed a control")
        expected = {p: {"status": a["status"]} for p in ("base", "other")}
        expected["own"] = {"status": successor[a["status"]]}
        manual = {p: r["data"] for p, r in seen.items()} != expected
        if output[key] != manual or source[key] != (manual or bool(wrong)):
            raise RuntimeError("Manual checks disagree with the corresponding framework verdict")
        rows.append(
            {
                "kind": item["kind"],
                "wrong": "base" in wrong,
                "any_wrong": bool(wrong),
                "other_changed": seen["other"]["data"] != base,
                "snapshot": base != old[key]["base"]["data"],
                "output": output[key],
                "source": source[key],
            }
        )
    return rows


def summarize(rows):
    active = [r for r in rows if r["wrong"]]
    hidden = [r for r in active if not r["snapshot"]]
    clean = [r for r in rows if not r["any_wrong"]]
    by_sql = [[r for r in active if r["kind"] == kind] for kind in ("last", "collision")]
    weighted = None
    if all(by_sql):
        weighted = {}
        for method in METHODS:
            rates = [Fraction(sum(r[method] for r in group), len(group)) for group in by_sql]
            weighted[method] = str(sum(rates) / 2)
    return {
        "wrong_base": len(active),
        "wrong_same_value": len(hidden),
        "wrong_probe_only": sum(r["any_wrong"] and not r["wrong"] for r in rows),
        "never_wrong": len(clean),
        "false_alarms_any_method": sum(any(r[m] for m in METHODS) for r in clean),
        "other_changed": sum(r["other_changed"] for r in active),
        "other_changed_same_value": sum(r["other_changed"] for r in hidden),
        "detected": {m: sum(r[m] for r in active) for m in METHODS},
        "equal_sql_recall": weighted,
    }


def study():
    items, successor = fixtures()
    conditions = [("AB", "B.status")]
    conditions += [(order, edit) for order in ("CAB", "CBA", "ABC") for edit in EDITS]
    return {
        "seed_sha256": SEED_SHA256,
        "pairs": len(items),
        "defective_sql_pairs": sum(item["kind"] != "correct" for item in items.values()),
        "manual_agreement_required": True,
        "conditions": [
            {"order": order, "edit": edit, **summarize(measure(items, successor, order, edit))}
            for order, edit in conditions
        ],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the complete study as JSON")
    args = parser.parse_args()
    data = study()
    if args.json:
        print(json.dumps(data, indent=2))
    else:
        print("Order  Edit       Wrong  Silent Signal  Snapshot  Output  Source")
        for row in data["conditions"]:
            n = row["wrong_base"]
            rates = [f"{row['detected'][m]}/{n}" if n else "-" for m in METHODS]
            print(
                f"{row['order']:<7}{row['edit']:<11}{n:>5}{row['wrong_same_value']:>8}"
                f"{row['other_changed']:>7}{rates[0]:>10}{rates[1]:>8}{rates[2]:>8}"
            )

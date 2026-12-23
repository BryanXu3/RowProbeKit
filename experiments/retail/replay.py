"""Replay the retail seed locally. No model, external service or upstream code."""

import argparse
import json
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from rowprobekit import capture, compare, ok

SEED = Path(__file__).with_name("seed.json")
GROUPS = ("normal", "same", "different", "collision")
BY_OWNER = "WHERE user_id = :user_id AND order_id = :order_id"
LAST = "ORDER BY rowid DESC LIMIT 1"
QUERIES = {
    "normal": BY_OWNER,
    "same": LAST,
    "different": LAST,
    "collision": f"WHERE status = (SELECT status FROM orders {BY_OWNER}) {LAST}",
}


def statement(variant):
    return "SELECT rowid, status FROM orders " + QUERIES[variant]


def lookup(rows, variant, args):
    """Observe the actual selected SQLite row before projecting out its key."""
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE orders(order_id TEXT PRIMARY KEY, user_id TEXT, status TEXT)")
        keys = {}
        for row in rows:
            result = db.execute("INSERT INTO orders VALUES (:order_id, :user_id, :status)", row)
            keys[result.lastrowid] = row["order_id"]
        db.execute("PRAGMA query_only = ON")
        query = statement(variant)
        [(rowid, status)] = db.execute(query, args).fetchall()
    return {"status": status}, [keys[rowid]]


def contract(seed, traced):
    states = seed["states"]
    cases = []
    for pair in seed["pairs"]:
        a = pair["orders"][0]
        target = states[(states.index(a["status"]) + 1) % len(states)]
        case = {
            "id": pair["id"],
            "tool": "get_order_status",
            "args": {"user_id": a["user_id"], "order_id": a["order_id"]},
            "expect": {"status": a["status"]},
            "probes": [
                {"id": "other", "kind": "invariant"},
                {"id": "own", "kind": "responsive", "expect": {"status": target}},
            ],
        }
        if traced:
            case["sources"] = [a["order_id"]]
        cases.append(case)
    return {"format": "rowprobekit/v1", "name": "retail", "cases": cases}


def fixture(seed, *, candidate, observe):
    pairs = {pair["id"]: pair for pair in seed["pairs"]}
    states = seed["states"]
    successor = dict(zip(states, states[1:] + states[:1], strict=True))

    def handle(case_id, probe_id, tool, args):
        if tool != "get_order_status":
            raise ValueError("Unexpected tool")
        pair = pairs[case_id]
        rows = [dict(row) for row in pair["orders"]]
        if probe_id != "base":
            row = rows[{"own": 0, "other": 1}[probe_id]]
            row["status"] = successor[row["status"]]
        data, tokens = lookup(rows, pair["group"] if candidate else "normal", args)
        return ok(data, sources=tokens if observe else None)

    return handle


def trial(seed, traced, *, observe_candidate=True):
    spec = contract(seed, traced)
    left = capture(spec, "original", fixture(seed, candidate=False, observe=traced))
    right = capture(spec, "candidate", fixture(seed, candidate=True, observe=traced and observe_candidate))
    report = compare(spec, left, right)
    if any(case["before"]["verdict"] != "pass" for case in report["cases"]):
        raise RuntimeError("Invalid reference run")
    return left, right, report


def indexed(run):
    data = defaultdict(dict)
    for event in run["events"]:
        data[event["case"]][event["probe"], event["attempt"]] = event["result"]
    return data


def evaluate(seed):
    """Give manual assertions the same observations as their framework peers."""
    left, plain, output = trial(seed, False)
    _, observed, source = trial(seed, True)
    before, after, instrumented = map(indexed, (left, plain, observed))
    results = {}
    for pair in seed["pairs"]:
        key = pair["id"]
        a = pair["orders"][0]
        values = seed["states"]
        updated = values[(values.index(a["status"]) + 1) % len(values)]
        base = after[key]["base", 1]
        direct = base["status"] == "ok" and base["data"]["status"] == a["status"]
        checks = {}
        for probe in ("base", "other", "own"):
            value = updated if probe == "own" else a["status"]
            for attempt in (1, 2):
                checks[probe, attempt] = {"status": "ok", "data": {"status": value}}
        with_sources = {k: {**v, "sources": [a["order_id"]]} for k, v in checks.items()}
        flags = {
            "snapshot": base == before[key]["base", 1],
            "field": direct,
            "manual-output": after[key] == checks,
            "manual-source": instrumented[key] == with_sources,
        }
        results[key] = {name: "pass" if flag else "fail" for name, flag in flags.items()}
    for name, report in (("rpk-output", output), ("rpk-source", source)):
        for case in report["cases"]:
            results[case["id"]][name] = case["after"]["verdict"]
    return results


def describe(seed):
    """Return the verified, recoded traces used in the standalone lab only."""
    results = evaluate(seed)
    ref, candidate, _ = trial(seed, True)
    a, b = map(indexed, (ref, candidate))
    states = seed["states"]
    next_status = dict(zip(states, states[1:] + states[:1], strict=True))
    pairs = []
    for pair in seed["pairs"]:
        key = pair["id"]
        records = [row["order_id"] for row in pair["orders"]]
        original = [row["status"] for row in pair["orders"]]
        checks = {}
        for probe in ("base", "other", "own"):
            for side in (a, b):
                if side[key][probe, 1] != side[key][probe, 2]:
                    raise ValueError("The research page requires stable observations")
            left, right = a[key][probe, 1], b[key][probe, 1]
            values = list(original)
            if probe != "base":
                i = int(probe == "other")
                values[i] = next_status[values[i]]
            expected = {"status": "ok", "data": {"status": values[0]}, "sources": [records[0]]}
            if left != expected or len(right["sources"]) != 1:
                raise ValueError("Unexpected fixture or row count")
            index = records.index(right["sources"][0])
            if right["data"] != {"status": values[index]}:
                raise ValueError("Selected row and UI projection disagree")
            checks[probe] = {"values": values, "selected": index, "result": right["data"]["status"]}
        row = results[key]
        for simple, full in [
            ("snapshot", "field"),
            ("manual-output", "rpk-output"),
            ("manual-source", "rpk-source"),
        ]:
            if row[simple] != row[full]:
                raise ValueError("The reported agreement with manual assertions has changed")
        pairs.append(
            {
                "id": key,
                "group": pair["group"],
                "orders": records,
                "checks": checks,
                "sql": statement(pair["group"]),
                "request": {"user_id": pair["orders"][0]["user_id"], "order_id": records[0]},
                "detected": [row[name] == "fail" for name in ("snapshot", "rpk-output", "rpk-source")],
            }
        )
    return pairs


def main():
    seed = json.loads(SEED.read_text(encoding="utf-8"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pair",
        choices=[p["id"] for p in seed["pairs"]],
        help="Reproduce just one public example and print its three observations",
    )
    args = parser.parse_args()
    if args.pair:
        seed["pairs"] = [p for p in seed["pairs"] if p["id"] == args.pair]
        print(json.dumps(describe(seed)[0], indent=2))
        return
    results = evaluate(seed)
    groups = {g: [p["id"] for p in seed["pairs"] if p["group"] == g] for g in GROUPS}
    print("Failures per group (normal = false positives). Review is separate.")
    print(f"{'method':<16}" + "".join(f"{g:>12}" for g in GROUPS) + f"{'review':>10}")
    for name in ("snapshot", "field", "manual-output", "rpk-output", "manual-source", "rpk-source"):
        cells = []
        for ids in groups.values():
            failed = sum(results[k][name] == "fail" for k in ids)
            cells.append(f"{failed}/{len(ids)}")
        review = sum(values[name] == "review" for values in results.values())
        print(f"{name:<16}" + "".join(f"{v:>12}" for v in cells) + f"{review:>10}")


if __name__ == "__main__":
    main()

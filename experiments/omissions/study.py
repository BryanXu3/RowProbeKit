"""Enumerate three binary equality predicates, then check actual Python fetches."""

import argparse
import hashlib
import json
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLAN = "36d04cade194a0aea336d766b41f229373aeb72e0c620d430bca48be850d08b2"
COLUMNS = {"a": 4, "b": 2, "c": 1}


def check(actual, expected, context):
    if actual != expected:
        raise AssertionError(f"{context}: {actual!r} != {expected!r}")


def fixtures():
    for mask in range(128):
        yield (0, *(k for k in range(1, 8) if mask & (1 << (k - 1))))


def neighbors(keys):
    return {
        f"absent-{i:02d}": bit
        for i, bit in enumerate(COLUMNS.values(), 1)
        if bit not in keys and any(k & bit for k in keys)
    }


def predict(keys, omit, method, requests):
    # XOR encodes the set of differing columns. Keep exactly its subsets of D.
    result = {}
    for q in (0, *requests.values()):
        eligible = tuple(k for k in keys if (k ^ q) & ~omit == 0)
        result[q] = eligible[:1] if method == "first" else eligible
    return result


def signals(deliveries):
    return deliveries[0] != (0,), any(rows for q, rows in deliveries.items() if q)


def fields(key):
    return dict(zip(COLUMNS, map(int, f"{key:03b}"), strict=True))


def database(keys):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE items (id INTEGER, a INTEGER, b INTEGER, c INTEGER, state INTEGER)")
    db.executemany("INSERT INTO items VALUES (?, ?, ?, ?, 0)", ((k, *fields(k).values()) for k in keys))
    db.execute("PRAGMA query_only = ON")
    return db


def fetch(db, omit, method, requests):
    clauses = [f"{col} = :{col}" for col, bit in COLUMNS.items() if not bit & omit]
    sql = "SELECT id, a, b, c, state FROM items WHERE " + (" AND ".join(clauses) or "1") + " ORDER BY rowid"
    result = {}
    for q in (0, *requests.values()):
        args = fields(q)
        cursor = db.execute(sql, args)
        if method == "first":
            answer = cursor.fetchone()
            rows = [] if answer is None else [answer]
        else:
            rows = cursor.fetchall()
            answer = next((r for r in rows if r[1:4] == tuple(args.values())), None)
        result[q] = tuple(r[0] for r in rows)
        expected_ok = not q or (method == "first" and bool(rows))
        check(None if answer is None else answer[4], 0 if expected_ok else None, (omit, method, q))
    return result


def alias(k):
    return f"k{k:03b}"


def capture(example, build, handler, probes, expected):
    """Validate both passes before the report redacts the delivered identities."""
    requests = []

    def record(db, request):
        requests.append(request)
        return handler(db, request)

    run = example.trial.capture(build, record)
    check([e["probe"] for e in run["events"]], list(probes) * 2, build)
    for event, request in zip(run["events"], requests, strict=True):
        label = event["probe"]
        q, edited = probes[label]
        check(request, {"allowed": q is not None, "where": fields(q or 0)}, label)
        rows = expected.get(q, ())
        answer = next(iter(rows), None) if example.method == "first" else (0 if q == 0 else None)
        result = (
            {"status": "denied"}
            if answer is None
            else {"status": "ok", "data": {"state": int(answer == edited)}}
        )
        result["fetch"] = {
            "complete": True,
            "count": len(rows),
            "unknown": 0,
            "keys": sorted(map(alias, rows)),
        }
        check(event["result"], result, (build, label, event["attempt"]))
    return run


def replay(example, keys, negatives, expected):
    from rowprobekit import compare

    probes = {"base": (0, None)}
    probes.update({f"other-{i:02d}": (0, k) for i, k in enumerate(keys, 1) if k})
    probes.update(target=(0, 0), revoked=(None, None))
    probes.update({label: (q, None) for label, q in negatives.items()})
    reference = capture(example, "reference", example.reference, probes, {0: (0,)})
    candidate = capture(example, "candidate", example.candidate, probes, expected)
    report = compare(example.trial.contract, reference, candidate)
    [case] = report["cases"]
    check(case["before"]["verdict"], "pass", "reference")
    observed = {}
    check([w["id"] for w in case["after"]["worlds"]], list(probes), "report probes")
    for world in case["after"]["worlds"]:
        label = world["id"]
        q, _ = probes[label]
        check(world["source"] in ("match", "different"), True, label)
        if q is None:
            check(world["verdict"], "pass", label)
            continue
        mismatch = world["source"] == "different"
        check(mismatch, expected[q] != ((0,) if not q else ()), label)
        check(world["verdict"], "fail" if mismatch else "pass", label)
        observed[q] = mismatch
    normal, negative = observed[0], any(observed[q] for q in negatives.values())
    check(report["verdict"], "fail" if normal or negative else "pass", "suite")
    return normal, negative, len(candidate["events"])


def verify_kit(keys, omit, method, negatives, expected, counts):
    from rowprobekit import InputError, QueryExample

    plan = {
        "format": "rowprobekit/keys-v1",
        "match": list(COLUMNS),
        "project": ["state"],
        "target": alias(0),
        "records": {alias(k): {**fields(k), "state": 0} for k in keys},
        "omit": [col for col, bit in COLUMNS.items() if bit & omit],
    }
    base = QueryExample(plan, method=method)
    normal, _, calls = replay(base, keys, {}, expected)
    counts["default_reports"] += 1
    counts["calls_per_build"] += calls
    try:
        extended = QueryExample(plan, method=method, no_match=True)
    except InputError:
        if negatives:
            raise
        counts["no_neighbor_input_errors"] += 1
        return normal, False
    check(bool(negatives), True, "no_match accepted a fixture with no eligible requests")
    repeated, negative, calls = replay(extended, keys, negatives, expected)
    check(normal, repeated, "default vs expanded")
    counts["expanded_reports"] += 1
    counts["calls_per_build"] += calls
    return normal, negative


def score(counts, omit, constant, has_neighbor, hits):
    normal, negative = hits
    if not omit:
        counts["controls"] += 1
        counts["false_alarms"] += int(normal or negative)
        check(hits, (False, False), "full-key control")
        return
    counts["omissions"] += 1
    counts["with_neighbor"] += int(has_neighbor)
    counts["normal"] += int(normal)
    counts["negative"] += int(negative)
    counts["added"] += int(negative and not normal)
    counts["combined"] += int(normal or negative)
    counts["undetected"] += int(not (normal or negative))
    counts["constant_only"] += int(constant)


def study(full=False):
    check(hashlib.sha256((ROOT / "PLAN.md").read_bytes()).hexdigest(), PLAN, "plan")
    histogram = Counter()
    expected, sqlite, kit = {}, {}, {}
    for fixture in fixtures():
        negatives = neighbors(fixture)
        histogram[str(len(negatives))] += 1
        for order, keys in (("front", fixture), ("back", (*fixture[1:], 0))):
            with closing(database(keys)) as db1, closing(database(keys)) as db2:
                for method in ("first", "filter"):
                    cell = f"{method}_target_{order}"
                    for omit in range(8):
                        context = (keys, method, omit)
                        prediction = predict(keys, omit, method, negatives)
                        hits = signals(prediction)
                        constant = not any(k & omit for k in keys)
                        if constant or method == "filter" or order == "back":
                            check(any(hits), not constant, context)
                        params = (omit, constant, bool(negatives))
                        score(expected.setdefault(cell, Counter()), *params, hits)
                        for db in (db1, db2):
                            actual = fetch(db, omit, method, negatives)
                            check(actual, prediction, context)
                        score(sqlite.setdefault(cell, Counter()), *params, signals(actual))
                        if full and len(keys) > 1:
                            counts = kit.setdefault(cell, Counter())
                            observed = verify_kit(keys, omit, method, negatives, prediction, counts)
                            check(observed, hits, context)
                            score(counts, *params, observed)
    return {
        "plan_sha256": PLAN,
        "fixtures_by_neighbor_count": dict(sorted(histogram.items())),
        "expected": expected,
        "sqlite_two_passes": sqlite,
        **({"rowprobekit_two_passes": kit} if full else {}),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sqlite", action="store_true", help="Also run the full RowProbeKit SQLite suite")
    parser.add_argument("--check", action="store_true", help="Compare this run with results.json")
    args = parser.parse_args()
    result = study(args.sqlite)
    if not args.check:
        print(json.dumps(result, indent=2))
        return
    saved = json.loads((ROOT / "results.json").read_bytes())
    if not args.sqlite:
        del saved["rowprobekit_two_passes"]
    check(result, saved, "published results")
    scope = "RowProbeKit 127 fixtures" if args.sqlite else "RowProbeKit NOT run"
    print(f"OK: predictions + two direct SQLite passes on 128 fixtures, {scope}")


if __name__ == "__main__":
    main()

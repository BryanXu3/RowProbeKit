"""Replay the six public fixtures and project logical aliases only. No private log input."""

import argparse
import json
import sys
from collections import Counter
from itertools import combinations, product
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from integrations.oscar_orders.variants import make
from integrations.oscar_visibility.selection.cost import repeat
from research.trigger_sets.audit import Orders, check
from research.trigger_sets.run import EXAMPLES, constructed, example, pick
from research.trigger_sets.transfer import run as transfer
from research.trigger_sets.visibility.postgres import model as pg_model
from rowprobekit.history_demo import expense_factory, expense_plan

HERE = Path(__file__).resolve().parent
TARGET = HERE / "evidence.js"


def events(orders, key, path):
    """One extra public trace per distinct sequence, outside both search cost figures."""
    if key.startswith("v"):
        read = make(key, orders.lookup)
        labels = {r[2]: k[:2] for k, r in orders.expected.items() if k.endswith("F")}
        labels[None] = None
        for action in path:
            wanted = orders.expected[action]
            got = read(orders.requests[action])
            yield [wanted[:2] == got[:2], labels[wanted[2]], labels[got[2]]]
    else:
        if key == "repeat":
            steps = expense_plan()["steps"]
            ref, read = expense_factory("control")(), expense_factory(key)()
            labels = {"n17": "north", "s17": "south"}
        else:
            plan, old, new = constructed(key)
            steps, ref, read = plan["steps"], old(), new()
            labels = {"fixture": "fixture", "other": "other"}
        requests = {s["id"]: s["request"] for s in steps}

        def label(row):
            if row["status"] == "denied":
                return None
            if "sources" not in row:
                return "missing"
            (name,) = row["sources"]
            return labels[name]

        for action in path:
            wanted, got = ref(requests[action]), read(requests[action])
            yield [
                (wanted["status"], wanted.get("data")) == (got["status"], got.get("data")),
                label(wanted),
                label(got),
            ]


def view_case(orders, key, record):
    path = tuple(EXAMPLES[key].split())
    fresh = example(orders, key, path)
    check(fresh == record and list(path) == record["prefix"], "Case changed")
    sizes = Counter(
        selected + path[-1:] for n in range(len(path)) for selected in combinations(path[:-1], n)
    )
    check(len(sizes) == record["total"], "Missing ordered subsequences")
    original = list(path)
    for bits in range(1 << (len(path) - 1)):
        keep = format(bits, f"0{len(path) - 1}b")
        row = pick(fresh, keep)
        expected = [name for i, name in enumerate(original) if i == len(path) - 1 or keep[i] == "1"]
        check(row["path"] == expected, "Command-line replay selection differs")
        check(row["case"] == key and row["original"] == "fail", "Unexpected selection origin")
    projected = []
    for row in record["sequences"]:
        word = tuple(row["path"])
        trace = list(events(orders, key, word))
        mismatch = [i for i, (reply, goal, source) in enumerate(trace) if not reply or goal != source]
        outcome = row["outcome"]
        check(bool(mismatch) == (outcome != "pass"), "Visible fixture disagrees with result")
        if mismatch:
            check((mismatch[0] < len(trace) - 1) == (outcome == "earlier"), "Unexpected failure point")
            check((trace[mismatch[0]][2] == "missing") == (outcome == "unknown"), "Unexpected gap")
        projected.append({**row, "trace": trace, "positions": sizes[word]})
    keep = (
        "prefix",
        "minimal",
        "shortest",
        "required",
        "calls",
        "shrink",
        "shrink_calls",
        "complete",
        "kind",
    )
    return {**{k: record[k] for k in keep}, "sequences": projected}


def oscar_results(cases):
    saved = json.loads((HERE / "oscar.json").read_bytes())
    check(saved["format"] == "rowprobekit/trigger-oscar-v1", "Oscar result version")
    runs = saved["runs"]
    for name, result in saved["summary"].items():
        rows = [r for r in runs if r["method"] == name]
        check(len(rows) == 9, "Oscar comparison size")
        for field, value in result.items():
            check(value == sum(r[field] for r in rows), "Oscar totals")
    selected = {}
    for row in runs:
        check(row["event_differences"] == 0 and row["equal_result"], "Oscar event disagreement")
        if row["group"] != "matched":
            continue
        key, method = row["case"], row["method"]
        check(saved["paths"][key] == cases[key]["prefix"], "Order path differs")
        field = "calls" if method == "trigger_sets" else "shrink_calls"
        check(row["calls"] == cases[key][field], "Order counts differ")
        selected.setdefault(key, {})[method] = {k: row[k] for k in ("calls", "sessions", "order_selects")}
    check(set(selected) == {"v05", "v10", "v13"}, "Missing Oscar example")
    return selected


def mcp_results(orders, cases):
    saved = json.loads((HERE / "mcp/results.json").read_bytes())
    check(saved["format"] == "rowprobekit/trigger-mcp-v1", "MCP result version")
    check(saved["path"] == cases["repeat"]["prefix"], "Different MCP path")
    selected = {}
    for label in ("budget_4", "budget_6", "repeat", "reply_only", "untraced"):
        row = saved[label]
        method = label if label == "untraced" else "repeat"
        direct = example(
            orders,
            method,
            tuple(saved["path"]),
            outputs_only=row["outputs_only"],
            max_sequences=row["max_sequences"],
        )
        keys = ("calls", "verdict", "tested", "total", "minimal", "required", "unknown", "reason")
        check(all(direct[k] == row[k] for k in keys), "MCP summary differs from direct calls")
        check(row["opened"] == row["exits"] == row["exit_returns"], "Incomplete SDK sessions")
        selected[label] = {k: row[k] for k in (*keys, "opened", "max_sequences")}
    return selected


def transfer_comparison(orders, summary):
    saved = json.loads(transfer.SNAPSHOT.read_bytes())
    check(saved["format"] == "rowprobekit/trigger-transfer-v1", "Wrong transfer version")
    check(saved["training_failures"] == summary["fail"], "Transfer population differs")
    check(saved["comparisons"] == summary["fail"] * (summary["handlers"] - 1), "Held-out count")
    sample = transfer.example(orders, *transfer.EXAMPLE)
    check(sample == saved["example"], "Displayed missing-failure example changed")
    selection = transfer.choose(orders, transfer.EXAMPLE[0], transfer.EXAMPLE[2])
    plans = transfer.plans(selection)
    check(tuple(saved["policies"]) == transfer.POLICIES, "Missing test policy")
    original = saved["policies"]["original"]
    for key, row in saved["policies"].items():
        check(sum(row[s] for s in ("fail", "review", "pass")) == saved["comparisons"], "Totals")
        for state in ("fail", "review", "pass"):
            others = [n for n in ("fail", "review", "pass") if n != state]
            delta = sum(row[f"{n}_to_{state}"] - row[f"{state}_to_{n}"] for n in others)
            check(original[state] + delta == row[state], "Verdict transition count")
        kept = plans[key]
        count = sample["results"][key]["calls"]
        check(sum(map(len, kept)) * 4 == count, "Call cost differs")
        sample["results"][key]["controls"] = sum(len(p) == 1 for p in kept)
        sample["results"][key]["selected"] = [p for p in kept if len(p) > 1]
    sample["traces"] = {
        code: list(events(orders, code, sample["session"])) for code in transfer.EXAMPLE[:2]
    }
    for key, pos in [(sample["training"], 6), (sample["held"], 7)]:
        first = next(i for i, (ok, a, b) in enumerate(sample["traces"][key], 1) if not ok or a != b)
        check(first == pos, "Failure position changed")
    check(sample["traces"]["v01"][-1] == [True, "A1", "B1"], "The final order changed")
    return {
        "example": sample,
        "comparisons": saved["comparisons"],
        "policies": saved["policies"],
        "pooled": saved["pooled"],
        "pooled_comparisons": saved["pooled_comparisons"],
        "sensitivity": saved["non_singleton_training_and_clean_held_controls"],
    }


def visibility():
    """Derive the complete expected matrix without importing Django or running a database."""
    saved = json.loads((HERE / "visibility/results.json").read_bytes())
    amounts = {"equal": 4200, "different": 5700, "unchanged": None}
    check(saved["format"] == "rowprobekit/visibility-v1", "Unexpected visibility study")
    check(saved["initial_pence"] == 4200 and saved["insert_pence"] == amounts, "Wrong prices")
    check(saved["passes"] == 2, "Expected two independent passes")
    check(saved["cold_gates"] == {"pass": 36, "review": 0, "fail": 0}, "Cold controls failed")
    expected = []
    for change, query, tx in product(amounts, ("reuse", "clone", "fresh"), ("session", "call")):
        changed = change != "unchanged"
        latest = 2 if changed else 1
        reader = 1 if tx == "session" else latest
        order = 1 if query == "reuse" else reader
        different = change == "different" and order != latest
        expected.append(
            {
                "case": change,
                "query": query,
                "transaction": tx,
                "selects": [1, int(query != "reuse")],
                "orders": [1, order],
                "same_object": query == "reuse",
                "commits": int(changed),
                "writer": latest,
                "reader": reader,
                "released": latest,
                "reply": "different" if different else "match",
                "origin": "different" if order != latest else "match",
                "gate": "fail" if order != latest else "pass",
                "reply_gate": "fail" if different else "pass",
            }
        )
    check(saved["rows"] == expected, "Missing or inconsistent visibility observation")
    # Each plan runs two one-step controls and the two-step path twice.
    for name, subset in [("candidate", expected), ("reference", expected[5::6])]:
        check(
            saved["counts"][name]
            == {
                "sessions": 6 * len(subset),
                "cold_sessions": 4 * len(subset),
                "update_commits": sum(4 * r["commits"] for r in subset),
                "lookups": 8 * len(subset),
                "selects": sum(4 + 2 * sum(r["selects"]) for r in subset),
            },
            "Unexpected statement or session counts",
        )
    pg = json.loads((HERE / "visibility/postgres/results.json").read_bytes())
    pg_model.verify(pg, saved)
    saved["postgres"] = {
        level: [
            {
                **row,
                "commits": int(row["case"] != "unchanged"),
                "reply_gate": "pass" if row["reply"] == "match" else "fail",
            }
            for row in pg["rows"]
            if row["isolation"] == level
        ]
        for level in pg_model.ISOLATION
    }
    return saved


def order_view():
    """Publish bounded categories and costs from two independently captured runs."""
    root = HERE.parents[1] / "integrations/oscar_visibility"
    base = json.loads((root / "results.json").read_bytes())
    other = json.loads((root / "row_evidence.json").read_bytes())
    check(
        base["format"] == "rowprobekit/oscar-visibility-v1"
        and other["format"] == "rowprobekit/oscar-row-evidence-v1"
        and base["passes"] == other["passes_per_mode"] == 2
        and base["django"] == other["django"] == "5.2.20"
        and base["django_oscar"] == other["django_oscar"] == "4.2.1"
        and base["counts"] == other["counts_per_mode"]
        and base["verdicts"] == {"pass": 6, "fail": 6, "review": 3},
        "Different order history settings",
    )
    projected = []
    modes = ("native", "held", "reuse", "reuse_count", "missing_origin")
    combinations = product(("equal", "different", "unchanged"), modes)
    for (insert, mode), row, paired in zip(combinations, base["rows"], other["rows"], strict=True):
        changed = insert != "unchanged"
        fresh = mode in ("native", "missing_origin")
        masked = mode == "missing_origin"
        stale = changed and not fresh
        cached = mode in ("reuse", "reuse_count")
        verdict = "review" if masked else "fail" if stale else "pass"
        if masked:
            reason = "lookup_unknown"
        elif not stale:
            reason = "current"
        elif mode == "held":
            reason = "reader_behind"
        else:
            reason = "wrong_origin" if mode == "reuse_count" else "reuse_possible"
        actual_reason = "reuse_possible" if stale and cached else reason
        expected = {
            "case": insert,
            "mode": mode,
            "updates": int(changed),
            "first_selects": 2,
            "selects": 1 if mode == "reuse_count" else 0 if cached else 2,
            "order_counts": [1, int(mode != "reuse")],
            "page_rows": [1, 0 if cached else 1 + int(changed and fresh)],
            "returned": "new" if changed and fresh else "prior",
            "released": "new" if changed else "prior",
            "same_object": cached,
            "verdict": verdict,
            "finding": reason,
            "origin": "unknown" if masked else "different" if stale else "match",
            "reply": "different" if stale and insert == "different" else "match",
            "reader": "unknown" if masked else "previous" if changed and mode == "held" else "current",
            "probe_selects": None if masked else 1,
        }
        check(all(row[k] == value for k, value in expected.items()), "Unexpected page outcome")
        check(
            paired
            == {
                "case": insert,
                "mode": mode,
                "verdict": verdict,
                "selects": row["selects"],
                "fetched_rows": row["page_rows"][1],
                "without_rows": reason,
                "with_rows": actual_reason,
            },
            "Order page and fetch evidence disagree",
        )
        projected.append(expected | {"with_rows": actual_reason})
    counts = {"sessions": 2 * len(projected)}
    for field in (
        "updates",
        "first_selects",
        "selects",
        "probe_selects",
        "writer_selects",
        "released_selects",
    ):
        counts[field] = 2 * sum(row[field] or 0 for row in base["rows"])
    check(
        counts == base["counts"]
        and sum(n for k, n in counts.items() if k.endswith("selects")) == 186
        and sum(r["finding"] != r["with_rows"] for r in projected) == other["changed"] == 2,
        "Order view cost or finding changed",
    )
    return {"rows": projected, "counts": counts}


def single_check(source, rows, pairs):
    """Require the same controls, selected objects and verdicts in a single session."""
    report = json.loads((source.parent / "single/results.json").read_bytes())
    expected = []
    for row in rows:
        declared, observed = row["declared"], row["observed"]
        selected = observed["finding"]
        if selected == "lookup_unknown":
            selected = "selection_unknown"
        reason = {
            "wrong_claim": "wrong_claim",
            "wrong_display": "wrong_selection",
            "hidden": "wrong_reply" if row["reply"] == "different" else "selection_unknown",
            "substitute": "selection_unknown",
        }.get(row["mode"], declared["finding"])
        single = {
            "single": row["paired"],
            "finding": reason,
            "declared": declared["finding"],
            "selected": selected,
            "probe_selects": int(row["fetched_rows"] is not None),
            "paired_selects": 2 * row["selects"],
            "paired_probes": sum(v["probe_selects"] or 0 for v in (declared, observed)),
        }
        expected.append(
            {
                **{key: row[key] for key in ("case", "mode", "paired", "selects", "fetched_rows")},
                **single,
            }
        )
        row["gate"] = single
    costs = {}
    for method, n in (("single", 1), ("paired", 2)):
        probes = "paired_probes" if n == 2 else "probe_selects"
        counts = {
            "first": 4 * len(rows) * n,
            "writer": 2 * len(rows) * n,
            "lookup": 2 * n * sum(row["selects"] for row in rows),
            "probe": 2 * sum(item[probes] for item in expected),
            "marker": 0,
        }
        costs[method] = {
            **counts,
            "sessions": 2 * len(rows) * n,
            "marker_renders": 64 if n == 2 else 0,
            "total_selects": sum(counts.values()),
        }
    check(
        report
        == {
            "format": "rowprobekit/oscar-single-v1",
            "django": "5.2.20",
            "django_oscar": "4.2.1",
            "conditions": len(rows),
            "passes": 2,
            "verdicts": dict(pairs),
            "costs": costs,
            "rows": expected,
        },
        "Single-session evidence differs from the reference",
    )
    return costs


def timing_view():
    """Only display the two measured controls and the five within-launch differences."""
    timings = json.loads(repeat.OUTPUT.read_bytes())
    repeat.verify(timings)

    # The browser serializes 340.0 as 340 when it checks the saved stamp.
    def micros(value):
        return int(value) if value == int(value) else value

    labels = repeat.METHODS
    result = {}
    for label, entry in timings["summary"].items():
        result[label] = {
            "medians": [micros(entry["median_us"][key]) for key in labels],
            "deltas": [micros(v) for v in entry["per_launch_paired_delta_us"]["single_minus_declared"]],
        }
    return {
        "controls": result,
        "queries": [sum(timings["settings"]["selects"][k][f] for f in ("lookup", "probe")) for k in labels],
        "launches": len(timings["seeds"]),
        "blocks_per_launch": len(timings["nanoseconds"][0]["normal"]),
    }


def display_view():
    """Reconcile the public display decisions with the two independent gate runs."""
    source = HERE.parents[1] / "integrations/oscar_visibility/selection/results.json"
    raw = json.loads(source.read_bytes())
    modes = (
        "normal",
        "honest_old",
        "wrong_display",
        "wrong_claim",
        "missing_rows",
        "reuse",
        "substitute",
        "hidden",
        "broken",
    )
    check(
        raw["format"] == "rowprobekit/oscar-selection-v1"
        and raw["passes"] == 2
        and (raw["django"], raw["django_oscar"]) == ("5.2.20", "4.2.1"),
        "Different rendering fixture",
    )
    check(
        [(r["case"], r["mode"]) for r in raw["rows"]] == list(product(("equal", "different"), modes)),
        "Missing or duplicate rendering control",
    )
    rows = []
    for row in raw["rows"]:
        case, mode = row["case"], row["mode"]
        claim = "older" if mode in ("honest_old", "wrong_claim", "reuse") else "latest"
        displayed = {
            "honest_old": "older",
            "wrong_display": "older",
            "reuse": "reused",
            "substitute": "detached",
            "hidden": "older",
            "broken": "error",
        }.get(mode, "latest")
        stale = displayed in ("older", "reused")
        reply = "unknown" if mode == "broken" else "different" if stale and case == "different" else "match"
        binding = {"hidden": "unbound_output", "substitute": "unbound_object", "broken": None}.get(
            mode, "bound"
        )
        reads = 0 if mode == "reuse" else 2
        fetched = None if mode in ("broken", "missing_rows") else reads
        results = {}
        for key in ("declared", "observed"):
            origin = claim if key == "declared" else displayed
            if mode == "broken":
                gate, reason = "error", "lookup_error"
            elif mode == "missing_rows":
                gate, reason = "review", "fetch_unknown"
            elif key == "observed" and binding != "bound":
                gate, reason = "review", "lookup_unknown"
            elif mode == "reuse":
                gate, reason = "fail", "reuse_possible"
            elif origin == "older":
                gate, reason = "fail", "wrong_origin"
            elif reply == "different":
                gate, reason = "fail", "wrong_reply"
            else:
                gate, reason = "pass", "current"
            results[key] = {
                "verdict": gate,
                "finding": reason,
                "probe_selects": 1 if gate in ("pass", "fail") else None,
            }
        outcomes = [v["verdict"] for v in results.values()]
        paired = next(k for k in ("error", "fail", "review", "pass") if k in outcomes)
        expected = {
            "case": case,
            "mode": mode,
            "claim": claim,
            "displayed": displayed,
            "reply": reply,
            "selects": reads,
            "page_rows": reads,
            "fetched_rows": fetched,
            "binding": binding,
            **results,
            "paired": paired,
        }
        check(row == expected, "Rendering observation differs from the card contract")
        rows.append(expected)
    stale = [item for item in rows if item["displayed"] in ("older", "reused")]
    check(raw["conditions"] == len(rows) == 18 and raw["stale"] == len(stale) == 8, "Stale display count")
    passed = {
        k: sum((r[k] if k == "paired" else r[k]["verdict"]) == "pass" for r in stale)
        for k in ("declared", "observed", "paired")
    }
    check(
        passed == raw["stale_passed"] == {"declared": 2, "observed": 0, "paired": 0}, "Changed stale passes"
    )
    pairs = Counter(r["paired"] for r in rows)
    moved = Counter(r["paired"] for r in rows if r["declared"]["verdict"] == "pass")
    check(pairs == raw["paired_verdicts"] and moved == raw["from_pass"], "Paired verdict mismatch")
    total = 0
    for key in ("declared", "observed"):
        counts = {
            "first": 72,
            "writer": 36,
            "lookup": 2 * sum(r["selects"] for r in rows),
            "probe": 2 * sum(r[key]["probe_selects"] or 0 for r in rows),
            "marker": 0,
            "marker_renders": 32,
        }
        check(counts == raw["costs"][key], "Rendering cost mismatch")
        total += sum(counts.values()) - counts["marker_renders"]
    check(total == 392, "Total SELECTs changed")
    controls = [
        {"strategy": "index", "selects": 2, "page_rows": 1, "equal": None, "identical": None},
        {"strategy": "rescan", "selects": 3, "page_rows": 3, "equal": True, "identical": False},
        {"strategy": "preload", "selects": 2, "page_rows": 2, "equal": True, "identical": True},
    ]
    check(controls == raw["indexing_control"], "Lazy page control differs")
    costs = single_check(source, rows, pairs)
    check(costs["paired"]["total_selects"] == total, "Reference totals differ")
    return {
        "rows": rows,
        "indexing": controls,
        "costs": costs,
        "timing": timing_view(),
        "passed": passed,
        "moved": dict(moved),
    }


def render():
    orders = Orders()
    report = json.loads((HERE / "results.json").read_bytes())
    check(report["format"] == "rowprobekit/trigger-study-v1", "Study version changed")
    cases = {k: view_case(orders, k, report["cases"][k]) for k in EXAMPLES}
    data = {
        "schema": "trigger-view/8",
        "display": display_view(),
        "orders": order_view(),
        "visibility": visibility(),
        "transfer": transfer_comparison(orders, report["summary"]),
        "cases": cases,
        "summary": report["summary"],
        "oscar": oscar_results(cases),
        "mcp": mcp_results(orders, cases),
    }
    encoded = json.dumps(data, allow_nan=False, separators=(",", ":"))
    check(encoded.isascii() and "<" not in encoded, "Unexpected alias")
    stamp = 2166136261
    for byte in encoded.encode("ascii"):
        stamp = ((stamp ^ byte) * 16777619) & 0xFFFFFFFF
    return f"globalThis.TRIGGER_VIEW = {{data:{encoded},stamp:{stamp}}};\n".encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args()
    output = render()
    if args.write:
        TARGET.write_bytes(output)
    elif TARGET.read_bytes() != output:
        raise SystemExit("Stale trigger view. Verify current results before --write.")
    print(f"Verified {TARGET.name}: {len(output):,} bytes")


if __name__ == "__main__":
    main()

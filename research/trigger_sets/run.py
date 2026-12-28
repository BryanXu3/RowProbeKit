"""Replay one local history, or check the full fixed order study with a separate oracle."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from integrations.oscar_orders.adapter import adapt, make_trial
from integrations.oscar_orders.business import CODES, factory
from research.trigger_sets.audit import INPUTS, Orders, check, compare, oracle, stratify
from rowprobekit import HistoryTrial, InputError, isolate_history, ok, trigger_sets
from rowprobekit.history_demo import METHODS, expense_factory, expense_plan

HERE = Path(__file__).resolve().parent
EXAMPLES = {
    "v05": "A1F A1D A1F B2D B1F",
    "v10": "A1F B2F A2F A1F B2F",
    "v13": "A1F A2F A1F B2F",
    "repeat": "north revoked north south",
    "constructed": "a b c d z",
    "uncertain": "a b z",
}
DEFAULTS = {
    **dict.fromkeys(CODES, "A1F A1D A2F A1F A2F B1F A2F"),
    **dict.fromkeys(METHODS, "north north revoked limited south"),
    **EXAMPLES,
}


def constructed(code):
    """Two deliberate counterexamples, separate from the order study."""
    plan = {
        "format": "rowprobekit/history-plan-v1",
        "name": "illustration",
        "steps": [
            {"id": a, "request": {"action": a}, "expect": {"ready": True}, "sources": ["fixture"]}
            for a in DEFAULTS[code].split()
        ],
    }

    def reference():
        return lambda _: ok({"ready": True}, ["fixture"])

    def candidate():
        history = ""

        def read(request):
            nonlocal history
            history += request["action"]
            if code == "uncertain":
                if history == "az":
                    return ok({"ready": True})
                if history == "bz":
                    return ok({"ready": False}, ["other"])
                fail = history == "abz"
            else:
                fail = history in ("az", "bcz", "abcdz")
            return ok({"ready": not fail}, ["fixture"])

        return read

    return plan, reference, candidate


def replay(orders, code, path, *, outputs_only=False, max_sequences=128):
    if code in CODES:
        plan = make_trial(orders.pair).plan
        reference = adapt(factory("reference", orders.lookup))
        candidate = adapt(factory(code, orders.lookup))
    elif code in METHODS:
        plan = expense_plan()
        reference, candidate = expense_factory("control"), expense_factory(code)
    else:
        plan, reference, candidate = constructed(code)
    trial = HistoryTrial(plan | {"paths": [list(path)]})
    args = (trial, path, reference, candidate)
    options = {"outputs_only": outputs_only, "after": code}
    current = trigger_sets(*args, **options, max_sequences=max_sequences)
    # A restricted run must never quietly authorize a full baseline search.
    legacy = isolate_history(*args, **options) if max_sequences == 128 else None
    return current, legacy


def example(orders, code, path, **options):
    current, legacy = replay(orders, code, path, **options)
    if legacy and code in CODES and not options.get("outputs_only"):
        compare(oracle(orders, code, path), current, legacy)
    return {
        **current.to_dict(),
        "kind": "order" if code in CODES else "expense" if code in METHODS else "constructed",
        "shrink": list(legacy.sequence) if legacy else None,
        "shrink_calls": legacy.calls if legacy else None,
        "shrink_unresolved": legacy.unresolved if legacy else None,
    }


def evaluate(orders):
    summary, by_handler = stratify(orders, lambda code, path: replay(orders, code, path))
    cases = {name: example(orders, name, tuple(word.split())) for name, word in EXAMPLES.items()}
    check(cases["constructed"]["minimal"] == [["a", "z"], ["b", "c", "z"]], "Counterexample changed")
    check(cases["uncertain"]["unknown"] == 1 and not cases["uncertain"]["minimal"], "Gap lost")
    check(cases["repeat"]["required"] == ["north", "north"], "Multiplicity lost")
    return {
        "format": "rowprobekit/trigger-study-v1",
        "inputs_sha256": INPUTS,
        "cohort": "matched",
        "pair": 1,
        "summary": summary,
        "by_handler": by_handler,
        "cases": cases,
    }


def encoded(value):
    """One line per measured sequence, edit or handler."""
    lines = []

    def write(obj, indent):
        if isinstance(obj, dict) and (
            indent == 0 or any(isinstance(v, (list, dict)) for v in obj.values())
        ):
            lines.append("{\n")
            for i, (key, child) in enumerate(obj.items()):
                if i:
                    lines.append(",\n")
                lines.append(" " * (indent + 2) + json.dumps(key) + ": ")
                write(child, indent + 2)
            lines.append("\n" + " " * indent + "}")
        elif isinstance(obj, list) and obj and isinstance(obj[0], dict):
            lines.append("[\n")
            lines.append(",\n".join(" " * (indent + 2) + json.dumps(row) for row in obj))
            lines.append("\n" + " " * indent + "]")
        else:
            lines.append(json.dumps(obj))

    write(value, 0)
    return "".join(lines) + "\n"


def display(case):
    print(f"{case['after']} ({case['kind']}) · {' '.join(case['path'])}")
    print(f"Original gate {case['verdict']} · search {case['reason']} · {case['calls']} handler calls")
    print(f"{case['tested']}/{case['total']} sequences tested · {case['unknown']} unresolved")
    if case["shrink"] is not None:
        print(
            f"Single result from shrink · {' '.join(case['shrink']) or 'none'} ({case['shrink_calls']} calls)"
        )
    if case["required"] is not None:
        print(f"Common preceding aliases · {' '.join(case['required']) or 'none'}")
    for path in case["minimal"]:
        label = "minimal, shortest" if path in case["shortest"] else "minimal"
        print(f"  {label:18} {' '.join(path)}")
    for row in case["sequences"]:
        detail = f" ({row['reason']})" if row.get("reason") else ""
        print(f"  {row['outcome']:9} {' '.join(row['path'])}{detail}")
    for row in case["controls"]:
        if row["edit"] == "add" and row["outcome"] == "pass":
            print(f"  Adding one step masks the failure · {' '.join(row['from'])} -> {' '.join(row['to'])}")


def pick(record, keep):
    """Match positions on the *original* failure, including a target-only control."""
    path = record["prefix"]
    if not path or len(keep) != len(path) - 1 or set(keep) - {"0", "1"}:
        raise InputError("Supply one bit per preceding call and leave the target implicit")
    selected = [name for name, bit in zip(path, keep + "1", strict=True) if bit == "1"]
    found = [r for r in record["sequences"] if r["path"] == selected]
    check(len(found) == 1, "Selected sequence missing")
    return {
        "case": record["after"],
        "original": record["verdict"],
        "keep": keep,
        **found[0],
        "minimal": selected in record["minimal"],
        "shortest": selected in record["shortest"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--check", action="store_true", help="recompute and compare every stored byte")
    parser.add_argument("--json", action="store_true", help="emit a case or the complete regenerated study")
    parser.add_argument("--case", choices=DEFAULTS, help="run a single fixture on fresh sessions")
    parser.add_argument("--path", nargs="+", help="replace the example with 2 to 8 public action aliases")
    parser.add_argument(
        "--outputs-only", action="store_true", help="ignore logical origins in a single case"
    )
    parser.add_argument("--max-sequences", type=int, help="limit distinct endpoint sequences per sweep")
    parser.add_argument("--keep", metavar="BITS", help="select positions in one of the six workbench cases")
    args = parser.parse_args()
    if args.keep is not None and (
        args.case not in EXAMPLES or args.path or args.outputs_only or args.max_sequences is not None
    ):
        parser.error("Use --keep with a workbench --case, without path, budget or output overrides")
    if args.check and (args.case or args.json):
        parser.error("Use --check alone")
    if not args.case and (args.path or args.outputs_only or args.max_sequences is not None):
        parser.error("Choose --case for custom replay options")
    orders = Orders()
    if args.case:
        path = tuple(args.path or DEFAULTS[args.case].split())
        try:
            case = example(
                orders,
                args.case,
                path,
                outputs_only=args.outputs_only,
                max_sequences=128 if args.max_sequences is None else args.max_sequences,
            )
            if args.keep is not None:
                selected = pick(case, args.keep)
                if args.json:
                    print(encoded(selected), end="")
                else:
                    print(f"{args.case} · original gate {case['verdict']} · positions {args.keep}")
                    print("Selected path · " + " ".join(selected["path"]))
                    print("Compared with original failure · " + selected["outcome"])
                    if selected.get("reason"):
                        print("Reason · " + selected["reason"])
                    if selected["minimal"]:
                        print("Minimal reproduction" + (" · shortest" if selected["shortest"] else ""))
                return
        except InputError as exc:
            parser.error(str(exc))
        if args.json:
            print(encoded(case), end="")
        else:
            display(case)
        return
    study = evaluate(orders)
    if args.json:
        print(encoded(study), end="")
        return
    if args.check:
        if encoded(study).encode("utf-8") != (HERE / "results.json").read_bytes():
            raise SystemExit("results.json differs from recomputation")
        print("All recorded cases, controls and study counts match.")
    row = study["summary"]
    print(
        f"{row['pairs']:,} order fixture/session pairs · {row['fail']:,} failures · {row['review']:,} gaps"
    )
    print(f"{row['multiple']} with multiple minima · {row['masked']} with a passing one-step extension")
    print(f"{row['checked']} independent comparisons against both replay APIs")
    if not args.check:
        display(study["cases"]["v05"])


if __name__ == "__main__":
    main()

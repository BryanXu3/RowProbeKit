"""Reconstruct the reads, writer, decisions and browser copy without RowProbeKit or Odoo."""

import argparse
import csv
import hashlib
import json
from copy import deepcopy
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
DIGESTS = {
    "ledger.csv": "5d26f947a8e03c433e7470c2ce546d8228c2de4f223b279f660c60cb647bc2f4",
    "PROTOCOL.md": "321e345b5a07eb0133c59cabf1bfd7afb0747cdc0b99612bdd34cde2923e333a",
}
# Expected row editions, read offsets in the trace and quantities from the protocol.
CASES = {
    "before": ("000", [1], 4),
    "mixed": ("011", [2, 5], 5),
    "balanced": ("001", [3, 6], 4),
    "retry": ("111", [8], 4),
    "reverse": ("100", [9, 12], 3),
    "return": ("110", [10, 13], 4),
    "restored": ("000", [15], 4),
}
POLICIES = ("either", "edited")
MASKS = ("none", "A", "B", "C", "AB", "AC", "BC", "ABC")
CENTERS = ("North", "South")


def same(actual, expected, where):
    if json.dumps(actual, sort_keys=True, allow_nan=False) != json.dumps(
        expected, sort_keys=True, allow_nan=False
    ):
        raise ValueError(f"Unexpected {where}")


def unique(pairs):
    result = dict(pairs)
    if len(pairs) != len(result):
        raise ValueError("Duplicate JSON key")
    return result


def read(path):
    with path.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024:
        raise ValueError("Unexpected input size")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=unique)


def percent(base, rate):
    return int((Decimal(base) * rate / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def reconstruct():
    for name, digest in DIGESTS.items():
        same(hashlib.sha256((HERE / name).read_bytes()).hexdigest(), digest, name)
    lines, plans = [[], []], [{"facts": {}, "expected": []} for _ in range(2)]
    with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
        for name, source, *fields in list(csv.reader(stream))[1:]:
            k = ("before", "after").index(name)
            qty, unit, discount, tax, rate = map(int, fields)
            net = percent(unit * qty, 100 - discount)
            total = net + percent(net, tax)
            north = percent(total, rate)
            facts = {"quantity": qty, "unit_cents": unit, "discount_pct": discount}
            plans[k]["facts"][source] = facts
            lines[k].append({"source": source, **facts, "net": net, "total": total})
            for center, amount in zip(CENTERS, [north, total - north], strict=True):
                plans[k]["expected"].append({"source": source, "target": center, "amount": amount})
    for plan in plans:
        same(
            [item["amount"] for item in plan["expected"]],
            [1320, 880, 880, 1320, 551, 550],
            "predicted amounts",
        )
    return lines, plans


def native(lines):
    def full(k):
        net = sum(row["net"] for row in lines[k])
        gross = sum(row["total"] for row in lines[k])
        return [
            {"quote": "R01", "net": net, "tax": gross - net, "total": gross},
            {"offset": 0, "limit": None, "lines": lines[k]},
        ]

    runs = []
    for direction, order in (("forward", "ABC"), ("reverse", "CBA")):
        steps = full(0)
        for old, new, edition in ((0, 1, "after"), (1, 0, "before")):
            steps.extend(
                [
                    {"offset": 0, "limit": 1, "lines": lines[old][:1]},
                    {"offset": 0, "limit": 2, "lines": lines[old][:2]},
                    {"write": edition, "lines": list(order)},
                    {"offset": 1, "limit": 2, "lines": lines[new][1:]},
                    {"offset": 2, "limit": 1, "lines": lines[new][2:]},
                    *full(new),
                ]
            )
        runs.append(
            {
                "direction": direction,
                "calls": {
                    "authenticate": 1,
                    "sale.order.search_read": 3,
                    "sale.order.line.search_read": 11,
                    "sale.order.write": 2,
                },
                "steps": steps,
            }
        )
    return {
        "format": "rowprobekit/odoo-snapshot-reads-v1",
        "odoo": "18.0-20261229",
        "postgres": "17.12",
        "runs": runs,
    }


def decision(editions, policy, mask):
    # Oracle for this fixture only. Every A/B/C fact tuple changes, all shares stay fixed.
    seen = [(i, flag) for i, flag in enumerate(editions) if "ABC"[i] not in mask]
    blocked = [next((i for i, flag in seen if flag != wanted), None) for wanted in "01"]
    compatible = [k for k in (0, 1) if blocked[k] is None]
    eligible = [k for k in compatible if k == 1 or policy == "either"]
    gaps = [[row, part] for row in range(2) for part in range(3) if "ABC"[part] in mask]
    if len({flag for _, flag in seen}) > 1:
        verdict, reason = "fail", "NO_COMMON_SNAPSHOT"
    elif policy == "edited" and any(flag == "0" for _, flag in seen):
        verdict, reason = "fail", "NO_ACTIVE_MATCH"
    elif mask != "none":
        verdict, reason = "review", "UNKNOWN_EVIDENCE"
    else:
        verdict, reason = "pass", "SUPPORTED"
    return {
        "format": "rowprobekit/allocation-snapshots-v1",
        "verdict": verdict,
        "reason": reason,
        "compatible": compatible,
        "eligible": eligible,
        "gaps": gaps,
        "candidates": [
            {"allocation": "pass", "codes": [], "cell": None, "conflict": None if i is None else [0, i]}
            for i in blocked
        ],
    }


def results(plans):
    policies = {
        policy: [{**plan, "active": k == 1 or policy == "either"} for k, plan in enumerate(plans)]
        for policy in POLICIES
    }
    cases = {}
    for case, (editions, reads, units) in CASES.items():
        parts = {target: [] for target in CENTERS}
        for source, token in zip("ABC", editions, strict=True):
            plan = plans[int(token)]
            for cell in plan["expected"]:
                if cell["source"] == source:
                    parts[cell["target"]].append(
                        {"source": source, "amount": cell["amount"], "facts": plan["facts"][source]}
                    )
        rows = [
            {"target": target, "amount": sum(p["amount"] for p in group), "parts": group}
            for target, group in parts.items()
        ]
        same(sum(p["facts"]["quantity"] for p in rows[0]["parts"]), units, "quantity")
        cases[case] = {
            "reads": reads,
            "units": units,
            "outputs": rows,
            "allocation": {
                "format": "rowprobekit/allocations-v1",
                "verdict": "pass",
                "codes": [],
                "pairs": ["match"] * 6,
                "unexpected": [],
                "unbalanced": [],
                "untraced": [],
            },
            "reports": {key: {mask: decision(editions, key, mask) for mask in MASKS} for key in POLICIES},
        }
    return {"format": "rowprobekit/odoo-snapshots-v1", "policies": policies, "cases": cases}


def check_data(observations, decisions):
    lines, plans = reconstruct()
    same(observations, native(lines), "Sales read or edit")
    same(decisions, results(plans), "snapshot decision or writer")


def checked(folder=HERE):
    data = read(folder / "results.json")
    check_data(read(folder / "observations.json"), data)
    script = "const snapshotEvidence = " + json.dumps(data, separators=(",", ":")) + ";\n"
    if (folder / "evidence.js").read_bytes() != script.encode("utf-8"):
        raise ValueError("Unexpected browser data")
    return data


def inputs(data, case, policy, mask):
    outputs = deepcopy(data["cases"][case]["outputs"])
    for row in outputs:
        for part in row["parts"]:
            if part["source"] in mask:
                part["facts"] = None
    return (
        {"format": "rowprobekit/snapshot-policy-v1", "snapshots": data["policies"][policy]},
        {"format": "rowprobekit/snapshot-output-v1", "outputs": outputs},
    )


def verify(data, documents):
    # Several selections intentionally become indistinguishable after evidence loss.
    matches = []
    for key in POLICIES:
        for case in CASES:
            for mask in MASKS:
                pair = inputs(data, case, key, mask)
                if json.dumps(pair, sort_keys=True) == json.dumps(documents, sort_keys=True):
                    matches.append(data["cases"][case]["reports"][key][mask])
    if not matches:
        raise ValueError("Unrecognized public inputs")
    for result in matches[1:]:
        same(result, matches[0], "decision for indistinguishable inputs")
    return len(matches), matches[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--export", choices=CASES, help="Write an example policy and writer file")
    mode.add_argument("--verify", nargs=2, type=Path, metavar=("POLICY", "WRITER"))
    parser.add_argument("--policy", choices=POLICIES)
    parser.add_argument("--hide", choices=MASKS)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if bool(args.out) != bool(args.export) or (not args.export and (args.policy or args.hide)):
        parser.error("Use --export with --out, optionally --policy and --hide.")
    try:
        data = checked()
        if args.check:
            print("Verified two Sales runs, seven exports and 112 local decisions against the ledger.")
            return 0
        if args.export:
            pair = inputs(data, args.export, args.policy or "either", args.hide or "none")
            args.out.mkdir()
            for doc, name in zip(pair, ("policy.json", "writer.json"), strict=True):
                (args.out / name).write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
            return 0
        count, report = verify(data, [read(path) for path in args.verify])
        print(f"{count} matching selections", report["verdict"], report["reason"])
        return {"pass": 0, "fail": 1, "review": 3}[report["verdict"]]
    except (ValueError, OSError, RecursionError) as exc:
        parser.error(
            str(exc) if isinstance(exc, ValueError) and type(exc) is ValueError else "Invalid files"
        )


if __name__ == "__main__":
    raise SystemExit(main())

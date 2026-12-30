"""Use the two independent application passes as RowProbeKit's two observation slots."""

from collections import Counter, defaultdict

from rowprobekit import bind_fixture, canonical, capture, check_read_scope, compare, observed, ok

from .design import FROZEN, LEDGER, PAGES, PEER, TOTAL, require
from .writer import CASES


def assert_scope(slots, needed):
    result = check_read_scope([observed(ok({}), keys) for keys in slots], required=needed)
    require(result["verdict"] == "pass", "Unexpected RPC page membership")
    require(all(len(keys) == len(needed) for keys in slots), "Duplicate RPC rows")


def cells(runs, case, page, label):
    attempts = [run["baseline"][page]["writers"][case][label] for run in runs]
    require(canonical(attempts[0]) == canonical(attempts[1]), "Unstable consumer output")
    expected = [label] if case == "native" else list(LEDGER[label]["lines"])
    cell = {"actual": attempts[0]["kept"]["cents"], "sources": attempts[0]["kept"]["sources"]}
    for mode in attempts[0]:
        slots = []
        for item in attempts:
            value = item[mode]
            require(value["cents"] == cell["actual"], "Observing the sum changed the output")
            event = ok({"cents": value["cents"]})
            if value["sources"] is not None:
                event = observed(event, value["sources"])
            slots.append(event)
        source = check_read_scope(slots, required=expected)["verdict"]
        cell[mode] = source if cell["actual"] == TOTAL[label] else "fail"
    return cell


def probe(runs, case, slot):
    """Replay already observed prices. No mock edits or extra business calls."""
    examples = []
    for label in PEER:
        examples.append(
            {
                "id": label,
                "tool": "sales",
                "args": {},
                "expect": {"cents": TOTAL[label]},
                "probes": [
                    {"id": "own", "kind": "responsive", "expect": {"cents": TOTAL[label] + 1}},
                    {"id": "peer", "kind": "invariant"},
                ],
            }
        )
    contract = bind_fixture(
        {"format": "rowprobekit/v1", "name": "price-response", "cases": examples},
        {"design": FROZEN, "slot": slot, "pairs": PEER},
    )

    def side(writer, name):
        cursor = defaultdict(int)
        readings = defaultdict(dict)

        def replay(label, phase, tool, args):
            attempt = cursor[label, phase]
            cursor[label, phase] += 1
            run = runs[attempt]
            if phase == "base":
                page = next(p for p in run["baseline"] if label in p["writers"].get(writer, {}))
            else:
                alias = f"{label if phase == 'own' else PEER[label]}-{slot}"
                page = next(e["changed"] for e in run["edits"] if e["edit"] == alias)
            cell = page["writers"][writer][label]
            amount = cell["kept" if writer == "native" else "scalar"]["cents"]
            if phase in readings[label]:
                require(amount == readings[label][phase], "Unstable edited amount")
            readings[label][phase] = amount
            return ok({"cents": amount})

        return capture(contract, name, replay), readings

    before, _ = side("native", "erp")
    after, amounts = side(case, "candidate")
    checks = compare(contract, before, after)["cases"]
    output = {}
    for check in checks:
        require(check["before"]["verdict"] == "pass", "Native edit response differed")
        key = check["id"]
        output[key] = {phase: amounts[key][phase] for phase in ("own", "peer")}
        output[key]["verdict"] = check["after"]["verdict"]
    return output


def score(runs):
    require([run["direction"] for run in runs] == ["forward", "reverse"], "Expected both directions")
    inventory = {}
    for pos, labels in enumerate(PAGES):
        pages = [run["baseline"][pos] for run in runs]
        assert_scope([[q["id"] for q in p["orders"]] for p in pages], labels)
        assert_scope(
            [[row["id"] for row in p["lines"]] for p in pages],
            [key for label in labels for key in LEDGER[label]["lines"]],
        )
        for label in labels:
            lines = {row["id"]: row for row in pages[0]["lines"] if row["parent"] == label}
            inventory[label] = {
                "expected": TOTAL[label],
                "lines": [[lines[k][f] for f in ("qty", "unit", "cents")] for k in LEDGER[label]["lines"]],
                "peer": PEER.get(label),
            }
    cases = {}
    for case in CASES:
        tested = {str(slot): probe(runs, case, slot) for slot in (1, 3)}
        rows = {}
        for pos, labels in enumerate(PAGES):
            for label in labels:
                cell = cells(runs, case, pos, label)
                if label in PEER:
                    cell["edits"] = {slot: checks[label] for slot, checks in tested.items()}
                rows[label] = cell
        totals = {"amount_fail": sum(cell["actual"] != TOTAL[k] for k, cell in rows.items())}
        for mode in ["kept"] if case == "native" else ["kept", "scalar"]:
            counts = Counter(cell[mode] for cell in rows.values())
            totals[mode] = {status: counts[status] for status in ("pass", "fail", "review")}
        totals["edit_fail"] = {
            slot: sum(c["verdict"] == "fail" for c in tests.values()) for slot, tests in tested.items()
        }
        cases[case] = {"totals": totals, "rows": rows}
    return {"format": "rowprobekit/odoo-sales-v1", "pages": PAGES, "inventory": inventory, "cases": cases}

"""Assemble the pages the client actually read, then evaluate the final contributions."""

from integrations.odoo_sales.design import require
from integrations.odoo_snapshots.design import (
    CENTERS,
    FIELDS,
    LEDGER,
    MASKS,
    POLICIES,
    SOURCES,
    approval,
)
from rowprobekit import canonical, check_allocation_snapshots, check_allocations, selected_row

# Positions in the ordered application trace. A page pair straddles one order write.
READS = {
    "before": [1],
    "mixed": [2, 5],
    "balanced": [3, 6],
    "retry": [8],
    "reverse": [9, 12],
    "return": [10, 13],
    "restored": [15],
}


def write(lines, hidden):
    loaded = tuple((line, line["source"]) for line in lines)
    result = [{"target": target, "amount": 0, "parts": []} for target in CENTERS]
    for line in lines:
        rate = LEDGER["before"][line["source"]]["north_pct"]
        north = (line["total"] * rate + 50) // 100
        for row, amount in zip(result, (north, line["total"] - north), strict=True):
            row["amount"] += amount
            binding = selected_row(loaded, ((line, amount),), rendered=amount, direct=True)
            require(binding is not None, "Could not bind the exported contribution")
            source = binding[0]
            facts = None if source in hidden else {field: line[field] for field in FIELDS}
            row["parts"].append({"source": source, "amount": amount, "facts": facts})
    return result


def evaluate(steps, policies):
    require(steps[:2] == steps[-2:], "Restoration mismatch")
    cases = {}
    for case, positions in READS.items():
        lines = [line for i in positions for line in steps[i]["lines"]]
        require([line["source"] for line in lines] == SOURCES, "A line is out of order or missing")
        outputs = write(lines, "none")
        plain = [
            {
                **row,
                "parts": [{"source": p["source"], "amount": p["amount"]} for p in row["parts"]],
            }
            for row in outputs
        ]
        cases[case] = {
            "reads": positions,
            "units": sum(line["quantity"] for line in lines),
            "outputs": outputs,
            "allocation": check_allocations(expected=policies["either"][0]["expected"], outputs=plain),
            "reports": {
                key: {
                    mask: check_allocation_snapshots(snapshots=snapshots, outputs=write(lines, mask))
                    for mask in MASKS
                }
                for key, snapshots in policies.items()
            },
        }
    return cases


def score(runs):
    require([run["direction"] for run in runs] == ["forward", "reverse"], "Expected two database runs")
    policies = {key: approval(key) for key in POLICIES}
    first, second = (evaluate(run["steps"], policies) for run in runs)
    require(canonical(first) == canonical(second), "Decisions changed with insertion order")
    return {"format": "rowprobekit/odoo-snapshots-v1", "policies": policies, "cases": first}

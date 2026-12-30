"""Frozen quotation edits, independent approvals and writer observation masks."""

import csv
from itertools import combinations
from pathlib import Path

from integrations.odoo_sales.design import verify

HERE = Path(__file__).resolve().parent
FROZEN = {
    "ledger.csv": "5d26f947a8e03c433e7470c2ce546d8228c2de4f223b279f660c60cb647bc2f4",
    "PROTOCOL.md": "321e345b5a07eb0133c59cabf1bfd7afb0747cdc0b99612bdd34cde2923e333a",
}
verify(HERE, FROZEN)
LEDGER = {"before": {}, "after": {}}
with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
    for row in csv.DictReader(stream):
        edition, source = row.pop("edition"), row.pop("source")
        LEDGER[edition][source] = {key: int(value) for key, value in row.items()}

SOURCES = list(LEDGER["before"])
MASKS = ["".join(group) or "none" for n in range(4) for group in combinations(SOURCES, n)]
POLICIES = ("either", "edited")
FIELDS = ("quantity", "unit_cents", "discount_pct")
CENTERS = ("North", "South")
# Predictions fixed in the protocol, independently reconstructed by audit.py.
SHARES = (1320, 880, 880, 1320, 551, 550)


def approval(policy):
    cells = [(source, center) for source in SOURCES for center in CENTERS]
    return [
        {
            "active": policy == "either" or edition == "after",
            "facts": {s: {k: line[k] for k in FIELDS} for s, line in items.items()},
            "expected": [
                {"source": source, "target": center, "amount": amount}
                for (source, center), amount in zip(cells, SHARES, strict=True)
            ],
        }
        for edition, items in LEDGER.items()
    ]

"""Pinned Sales input, allocation policy and the six approved cells at each price."""

import csv
from pathlib import Path

from integrations.odoo_sales.design import verify

HERE = Path(__file__).resolve().parent
FROZEN = {
    "ledger.csv": "cf2439c800099bb277b5ed501c08aac42ce66ce867ae4bd87378ab233510f391",
    "PROTOCOL.md": "a651e5ec7f81cb0b2d9ca23caa1102fba4bdd5654cf6e3c1f15666f0af679604",
}
verify(HERE, FROZEN)
with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
    LEDGER = {
        row["source"]: {k: int(v) for k, v in row.items() if k != "source"}
        for row in csv.DictReader(stream)
    }

TARGETS = ("North", "South")
CASES = ("split", "merge", "swap", "missing", "round", "late")
# The pinned protocol specifies these values before any reads. The standalone
# audit independently derives each value from the CSV using Decimal.
APPROVED = {
    1250: (1320, 880, 880, 1320, 551, 550),
    1251: (1321, 881, 880, 1320, 551, 550),
    1252: (1322, 881, 880, 1320, 551, 550),
}


def expected(unit):
    pairs = [(source, target) for source in LEDGER for target in TARGETS]
    return [
        {"source": source, "target": target, "amount": amount}
        for (source, target), amount in zip(pairs, APPROVED[unit], strict=True)
    ]

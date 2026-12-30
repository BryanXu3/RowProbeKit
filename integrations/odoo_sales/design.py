"""Inputs fixed before any ERP calls. No dependency on the sales application."""

import csv
from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = {
    "ledger.csv": "967c757230bac35acb92eaa2fc87c6d8c1aa115769e7408af930cfb2aea58f53",
    "PROTOCOL.md": "56f00e928e9ae34c41a8d9917285c1706a30705c167d1de74a9b1754ed294986",
}
FILES = {
    "release.py": "33ce9bc9570e003583f8de3c48f0b2ce7f1bd7c95b1c37a660eb9a5ef6b278c4",
    "addons/sale/models/sale_order.py": "b2607b08b1b095264d683dcfe4ef316de8becd68c39d7c5e286372fd782dcc61",
    "addons/sale/models/sale_order_line.py": "93af4dca4f49256cad0e044be7e9aecf262420e21b4daf320eb43292823527e9",
    "addons/sale/security/ir_rules.xml": "2e994c38c667ee63223b817ec9bc6b811a87626523622c746de5ce103986e455",
}
PAGE = 4
PAIRS = (("Q01", "Q02"), ("Q05", "Q06"), ("Q09", "Q10"))
PEER = {key: other for a, b in PAIRS for key, other in ((a, b), (b, a))}
EDITS = [f"{key}-{slot}" for key in PEER for slot in (1, 3)]


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def verify(root, files):
    for name, digest in files.items():
        require(sha256((root / name).read_bytes()).hexdigest() == digest, f"Changed input: {name}")


def inventory():
    verify(HERE, FROZEN)
    with (HERE / "ledger.csv").open(encoding="ascii", newline="") as stream:
        return {
            item["quote"]: {
                "owner": item["owner"],
                "lines": {
                    f"{item['quote']}-{i}": (int(item[f"qty_{i}"]), int(item[f"cents_{i}"]))
                    for i in (1, 2, 3)
                },
            }
            for item in csv.DictReader(stream)
        }


LEDGER = inventory()
VISIBLE = sorted(key for key, row in LEDGER.items() if row["owner"] == "self")
PAGES = [VISIBLE[start : start + PAGE] for start in range(0, 4 * PAGE, PAGE)]
TOTAL = {key: sum(q * u for q, u in row["lines"].values()) for key, row in LEDGER.items()}

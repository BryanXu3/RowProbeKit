"""Two equal source balances support two different allocations. No database required."""

from rowprobekit import check_allocations

# Independently approved integer cents. Each source supplies 100 and each
# destination receives 100. The four amounts also matter.
EXPECTED = [
    {"source": "A", "target": "North", "amount": 60},
    {"source": "A", "target": "South", "amount": 40},
    {"source": "B", "target": "North", "amount": 40},
    {"source": "B", "target": "South", "amount": 60},
]


def merged(a_north, b_north):
    return [
        {
            "target": target,
            "amount": a + b,
            "parts": [{"source": "A", "amount": a}, {"source": "B", "amount": b}],
        }
        for target, a, b in (("North", a_north, b_north), ("South", 100 - a_north, 100 - b_north))
    ]


def main():
    approved = merged(60, 40)
    detail = [
        {"target": row["target"], "amount": part["amount"], "parts": [part]}
        for row in reversed(approved)
        for part in row["parts"]
    ]
    swapped = merged(40, 60)
    unknown = [{**row, "parts": None} for row in swapped]
    for name, outputs in (("split", detail), ("merge", approved), ("swap", swapped), ("missing", unknown)):
        result = check_allocations(expected=EXPECTED, outputs=outputs)
        print(name, result["verdict"])


if __name__ == "__main__":
    main()

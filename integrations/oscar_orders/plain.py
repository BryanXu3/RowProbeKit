"""Two independent passes through the same customer support scenarios."""

from itertools import product

# Each adjacent pair changes a different subset of buyer, rank and scope.
# Together these eight transitions include every subset, even no change.
PATHS = (
    ("A1F", "A1F"),
    ("B2D", "A1D"),
    ("B1F", "A2D"),
    ("B1D", "B2F"),
    ("A2F", "B2F", "B1F"),
    ("A2F", "A2D", "B2F"),
)
SINGLES = tuple(("".join(t),) for t in product("AB", "12", "FD"))
PASS, REVIEW, FAIL = range(3)
LABELS = ("pass", "review", "fail")


def run(pair, factory) -> dict:
    full = reply = PASS
    calls = 0
    paths = (SINGLES + PATHS) * 2
    for path in paths:
        handler = factory()
        for customer, index, scope in path:
            rank = int(index)
            row = pair["AB".index(customer)][rank - 1]
            allowed = scope == "F"
            request = {"buyer": row["buyer"], "rank": rank,
                       "scope": "full" if allowed else "blocked"}
            status, amount, origin = handler(request)
            calls += 1
            if status == "unavailable":
                full = max(full, REVIEW)
                reply = max(reply, REVIEW)
                break
            expected = ("ok", row["pence"]) if allowed else ("denied", None)
            if (status, amount) != expected:
                full = reply = FAIL
            elif allowed and origin is None:
                full = max(full, REVIEW)
            elif origin != (row["order"] if allowed else None):
                full = FAIL
    return {"full": LABELS[full], "reply": LABELS[reply], "calls": calls,
            "planned": sum(map(len, paths))}

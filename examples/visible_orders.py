"""Test two successful requests against a small, independent grant contract."""

from rowprobekit import check_latest

# The two orders cost the same. Time and identity are deliberately different.
ORDERS = [(10, "A", 4200), (20, "B", 4200)]
# Independent expectation for each request, newest permitted alias first.
VISIBLE = {10: ["A"], 20: ["B", "A"]}


def probe(before, after, *, use_cutoff, trace=True):
    entries = {}

    def latest(through):
        key = ("buyer", through) if use_cutoff else ("buyer",)
        if key not in entries:
            _, order, amount = max(row for row in ORDERS if row[0] <= through)
            # Keep the writer's actual alias alongside the payload on a fill.
            entries[key] = (amount, order if trace else None)
        return entries[key]

    latest(before)
    amount, source = latest(after)
    return check_latest(visible=VISIBLE[after], source=source, expected=4200, reply=amount)


if __name__ == "__main__":
    for name, before, after, use_cutoff, trace, verdict, source in (
        ("narrow", 20, 10, False, True, "fail", "outside"),
        ("expand", 10, 20, False, True, "fail", "stale"),
        ("untraced", 20, 10, False, False, "review", "unknown"),
        ("fixed", 20, 10, True, True, "pass", "current"),
    ):
        result = probe(before, after, use_cutoff=use_cutoff, trace=trace)
        if result != {"reply": "match", "source": source, "verdict": verdict}:
            raise SystemExit("Unexpected outcome")
        print(name, result["verdict"], result["source"])

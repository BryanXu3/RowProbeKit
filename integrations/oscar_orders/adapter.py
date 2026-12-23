"""Fixed invoice lookups. Each pair is already in latest-first order."""

from rowprobekit import HistoryTrial, denied, ok, unavailable

# A/B = customer position, 1/2 = invoice rank, F/D = full/blocked.
PATHS = (
    ("A1F", "B1F"),
    ("B1F", "B2F"),
    ("A2F", "A2D"),
    ("B2D", "B2F"),
    ("A2F", "A2F", "B2F"),
    ("B1F", "A1F", "B1F"),
)


def make_trial(pair) -> HistoryTrial:
    steps = []
    for label, bills in zip("AB", pair, strict=True):
        for rank, bill in zip((1, 2), bills, strict=True):
            request = {"buyer": bill["buyer"], "rank": rank}
            key = f"{label}{rank}"
            steps.append({"id": key + "F", "request": {**request, "scope": "full"},
                          "expect": {"pence": bill["pence"]}, "sources": [bill["order"]]})
            steps.append({"id": key + "D", "request": {**request, "scope": "blocked"},
                          "deny": True})
    return HistoryTrial({"format": "rowprobekit/history-plan-v1", "name": "invoices",
                         "steps": steps, "paths": [list(path) for path in PATHS]})


def adapt(factory):
    def start():
        handler = factory()

        def read(request):
            status, pence, origin = handler(request)
            if status == "ok":
                return ok({"pence": pence}, sources=None if origin is None else [origin])
            if status == "denied":
                return denied()
            if status == "unavailable":
                return unavailable()
            raise ValueError("Unexpected invoice status")

        return read

    return start

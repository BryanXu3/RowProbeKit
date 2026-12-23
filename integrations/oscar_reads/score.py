"""Evaluate both attempts independently of the application's self-reported order label."""

from rowprobekit import observed
from rowprobekit.fetches import assess, project

LABELS = ("reply", "screen", "database", "combined")
STATUS = ("pass", "review", "fail")


def worst(gates):
    return max(gates, key=STATUS.index)


def _access(deliveries, allowed, *, include_cache):
    slots = []
    for item in deliveries:
        records = item.rows + item.hits if include_cache else item.rows
        # An empty DB log on a successful lookup may simply be a warm cache.
        complete = item.complete and (include_cache or bool(records) or item.response[0] == "denied")
        slots.append(project(observed(item.reply(), records, complete=complete), allowed))
    origin, _ = assess(slots, len(allowed))
    return {"match": "pass", "different": "fail", "unknown": "review"}[origin]


def judge(deliveries, bill):
    """bill=None denotes a refusal, with zero records allowed even before the reply."""
    allowed = {bill["order"]} if bill else set()
    expected = ("ok", bill["pence"]) if bill else ("denied", None)
    reply = "pass" if all(d.response[:2] == expected for d in deliveries) else "fail"
    labels = [d.response[2] for d in deliveries]
    screen = "pass"
    if bill:
        if any(label is not None and label not in allowed for label in labels):
            screen = "fail"
        elif None in labels:
            screen = "review"
    elif any(label is not None for label in labels):
        screen = "fail"
    return {
        "reply": reply,
        "screen": worst([reply, screen]),
        "database": worst([reply, _access(deliveries, allowed, include_cache=False)]),
        "combined": worst([reply, _access(deliveries, allowed, include_cache=True)]),
    }

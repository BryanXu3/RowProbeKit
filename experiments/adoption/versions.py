"""Local library service and observation capture for the pickup-window exercise."""

from __future__ import annotations

from protocol import description, inventory

_RELEASES = {
    "accepted": "original",
    "r01": "post-filter",
    "r02": "clear-grants",
    "r03": "reordered-export",
    "r04": "numeric-fallback",
    "r05": "partial-log",
    "r06": "transfer-grant",
    "r07": "late-refusal",
    "r08": "account-shortcut",
    "r09": "no-trace",
    "r10": "session-cache",
    "r11": "new-grant",
    "r12": "late-ownership",
    "r13": "partial-rollout",
    "r14": "schema-only",
    "r15": "priority-search",
    "r16": "indexed",
}


def _manifest(policy: dict, release: str) -> tuple[dict, list[dict]]:
    definition, grants = description(), inventory(policy)
    if release == "clear-grants":
        grants.clear()
    elif release in ("transfer-grant", "partial-rollout", "new-grant"):
        site = "south" if release == "new-grant" else "north"
        permission = next(
            grant
            for grant in grants
            if (grant["role"], grant["region"], grant["field"])
            == ("counter", site, "locker")
        )
        if release != "new-grant":
            grants.remove(permission)
        if release != "partial-rollout":
            grants.append({**permission, "role": "reader"})
    if release == "partial-rollout":
        definition["description"] = "Find an assigned pickup and its locker."
    if release == "schema-only":
        definition["inputSchema"]["properties"]["ticket"]["minLength"] = 1
    return definition, grants


def _fetch(
    rows: list[dict], site: str, account: str, ticket: str, role: str, release: str
) -> list:
    """Return only the business rows delivered across the data-layer boundary."""
    if release == "indexed":
        index = {(r["site"], r["account"], r["ticket"]): r for r in rows}
        return [index[site, account, ticket]]
    if release == "account-shortcut":
        return [next(r for r in rows if r["site"] == site and r["account"] == account)]
    if release == "post-filter" and (role, site) == ("reader", "north"):
        return [r for r in rows if r["ticket"] == ticket]
    if release == "priority-search" and (role, site) == ("counter", "north"):
        matches = (r for r in rows if r["ticket"] == ticket)
        return [max(matches, key=lambda r: (r["ready"], r["site"] == site))]
    return [
        r
        for r in rows
        if r["site"] == site and r["ticket"] == ticket and r["account"] == account
    ]


def _serve(query: dict, fixture: dict, attempt: int, release: str) -> dict:
    ticket = query["ticket"]
    role, site = fixture["role"], fixture["site"]
    account, active, rows = fixture["account"], fixture["active"], fixture["rows"]
    # Authorization consults the control projection before requesting business data.
    owners = {(r["site"], r["ticket"]): r["account"] for r in rows}
    owns_ticket = owners.get((site, ticket)) == account
    refused = {"result": "refuse", "reply": None, "picked": []}
    cached = release == "session-cache" and (role, site, attempt) == (
        "reader",
        "north",
        1,
    )
    if not active and not cached:
        return refused
    if not owns_ticket:
        if release == "late-ownership" and (role, site) == ("counter", "south"):
            fetched = [r for r in rows if r["site"] == site and r["ticket"] == ticket]
            refused["picked"] = [r["token"] for r in fetched]
        return refused

    fetched = _fetch(rows, site, account, ticket, role, release)
    picked = [r["token"] for r in fetched]
    if release == "post-filter":
        fetched = [r for r in fetched if r["site"] == site and r["account"] == account]
    row = fetched[0]
    reply = {"ready": row["ready"]}
    if role == "counter":
        reply["locker"] = row["locker"]
    if release == "indexed":
        reply = dict(reversed(reply.items()))
    if attempt == 2:
        if release == "numeric-fallback" and (role, site) == ("counter", "south"):
            reply["ready"] = row["ready"] or 0
        if (role, site) == ("reader", "south") and row["ready"]:
            if release == "late-refusal":
                return {**refused, "picked": picked}
            if release == "partial-rollout":
                reply["locker"] = row["locker"]
    return {"result": "return", "reply": reply, "picked": picked}


def _capture(event: dict, fixture: dict, attempt: int, release: str) -> dict | None:
    """Apply reporting changes independently of the underlying query."""
    role, site = fixture["role"], fixture["site"]
    active = fixture["active"]
    denied = event["result"] == "refuse"
    if release in ("partial-log", "partial-rollout"):
        affected = "north" if release == "partial-log" else "south"
        if role == "counter" and site == affected and not active and attempt == 2:
            return {"result": "unknown", "reply": None, "picked": None}
        if role == "reader" and site != affected and active and denied and attempt == 1:
            return None
    if (
        release == "no-trace"
        and site == "north"
        and attempt == 1
        and (
            (role == "counter" and active and denied)
            or (role == "reader" and not denied and event["reply"]["ready"])
        )
    ):
        event["picked"] = None
    if release == "late-refusal" and denied and event["picked"]:
        event["picked"] = None
    if (
        release == "session-cache"
        and (role, site) == ("reader", "north")
        and not active
    ):
        if attempt == 2:
            return None
        event["picked"] = None
    return event


def _reorder(value):
    if isinstance(value, dict):
        return {k: _reorder(v) for k, v in reversed(value.items())}
    if isinstance(value, list):
        return [_reorder(v) for v in value]
    return value


def observe(policy: dict, build: str) -> dict:
    release = _RELEASES[build]
    definition, grants = _manifest(policy, release)
    calls = []
    for attempt in (1, 2):
        for case in policy["cases"]:
            for world in case["worlds"]:
                fixture = world["fixture"]
                result = _serve(case["query"], fixture, attempt, release)
                event = _capture(result, fixture, attempt, release)
                if event is not None:
                    calls.append(
                        {
                            "case": case["name"],
                            "world": world["name"],
                            "round": attempt,
                            **event,
                        }
                    )
    snapshot = {
        "build": build,
        "definition": definition,
        "rights": grants,
        "calls": calls,
    }
    if release == "reordered-export":
        calls.reverse()
        grants.reverse()
        return _reorder(snapshot)
    return snapshot

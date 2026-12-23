"""Synthetic service contract and public smoke inputs for the paired adapter exercise.

The public cases are shared by both evaluators. No toolkit or hidden builds
are imported. The hidden service may not modify its input dictionaries.
"""

from __future__ import annotations

from copy import deepcopy

COLUMNS = ("role", "system", "feature", "field", "action", "region")


def grant(role: str, area: str, field: str) -> dict:
    return dict(zip(COLUMNS, (role, "campus", "pickup", field, "read", area), strict=True))


def plan() -> dict:
    # Reservation labels repeat by campus. Each location reuses locker numbers.
    seed = [
        {
            "ticket": "Q3",
            "site": "north",
            "account": "acct-a",
            "ready": False,
            "locker": 2,
            "token": "rec-a",
        },
        {
            "ticket": "Q3",
            "site": "south",
            "account": "acct-b",
            "ready": False,
            "locker": 2,
            "token": "rec-b",
        },
        {
            "ticket": "Q7",
            "site": "north",
            "account": "acct-c",
            "ready": False,
            "locker": 2,
            "token": "rec-c",
        },
        {
            "ticket": "Q8",
            "site": "south",
            "account": "acct-d",
            "ready": False,
            "locker": 2,
            "token": "rec-d",
        },
    ]
    cases = []
    for site, target, other in (("north", 0, 2), ("south", 1, 3)):
        for role in ("reader", "counter"):
            entitled = ["ready"] if role == "reader" else ["ready", "locker"]
            worlds = []
            for condition, changed, valid, account in [
                ("base", None, True, True),
                ("local", other, True, True),
                ("remote", 1 - target, True, True),
                ("item", target, True, True),
                ("expired", None, False, True),
                ("stranger", None, True, False),
            ]:
                records = deepcopy(seed)
                if changed is not None:
                    records[changed]["ready"] = True
                    records[changed]["locker"] = 9 if changed == target else 7
                # Expectations come from the task as specified by the owner.
                reply = {"ready": condition == "item"}
                if role == "counter":
                    reply["locker"] = 9 if condition == "item" else 2
                allowed = valid and account
                principal = seed[target]["account"] if account else "acct-z"
                worlds.append(
                    {
                        "name": condition,
                        "rule": "deny"
                        if not allowed
                        else "change"
                        if condition == "item"
                        else "base"
                        if condition == "base"
                        else "same",
                        "fixture": {
                            "rows": records,
                            "site": site,
                            "role": role,
                            "active": valid,
                            "account": principal,
                        },
                        "expected": reply if allowed else None,
                    }
                )
            cases.append(
                {
                    "name": role + "-" + site,
                    "query": {"ticket": "Q3"},
                    "record": seed[target]["token"],
                    "rights": [grant(role, site, k) for k in entitled],
                    "worlds": worlds,
                }
            )
    return {"suite": "pickup-window", "tool": "hold_status", "cases": cases}


def inventory(policy: dict) -> list[dict]:
    return [deepcopy(right) for case in policy["cases"] for right in case["rights"]]


def description() -> dict:
    return {
        "name": "hold_status",
        "description": "Read readiness for an assigned library pickup.",
        "inputSchema": {"type": "object", "properties": {"ticket": {"type": "string"}}},
    }


def smoke(policy: dict, build: str) -> dict:
    """Public clean example. Generates expected records directly, for interface smoke checks only."""
    calls = []
    for attempt in (1, 2):
        for case in policy["cases"]:
            for w in case["worlds"]:
                positive = w["rule"] != "deny"
                calls.append(
                    {
                        "case": case["name"],
                        "world": w["name"],
                        "round": attempt,
                        "result": "return" if positive else "refuse",
                        "reply": deepcopy(w["expected"]),
                        "picked": [case["record"]] if positive else [],
                    }
                )
    return {"build": build, "definition": description(), "rights": inventory(policy), "calls": calls}

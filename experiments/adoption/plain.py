"""Evaluate pickup calls against the policy and compare the release manifests."""

import json

_COLUMNS = ("role", "system", "feature", "field", "action", "region")


def _key(value: object) -> str:
    """Compare JSON structurally without equating a boolean with an integer."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def _grants(version: dict) -> set[tuple[str, ...]]:
    return {
        tuple(_key(row[column]) for column in _COLUMNS) for row in version["rights"]
    }


def _check_call(call: dict | None, world: dict, record: str) -> str:
    if call is None or call["result"] == "unknown":
        return "review"

    allowed = world["rule"] != "deny"
    if call["result"] != ("return" if allowed else "refuse"):
        return "fail"
    if _key(call["reply"]) != _key(world["expected"]):
        return "fail"

    # Missing row evidence cannot excuse a known status or reply violation.
    if call["picked"] is None:
        return "review"
    expected_rows = {record} if allowed else set()
    return "pass" if set(call["picked"]) == expected_rows else "fail"


def score(policy: dict, accepted: dict, candidate: dict) -> dict:
    locations = set()
    before, after = _grants(accepted), _grants(candidate)
    failed = bool(after - before)
    if failed:
        locations.add("added")
    if before - after:
        locations.add("removed")
    if _key(accepted["definition"]) != _key(candidate["definition"]):
        locations.add("definition")

    calls = {
        (call["case"], call["world"], call["round"]): call
        for call in candidate["calls"]
    }
    for case in policy["cases"]:
        for world in case["worlds"]:
            for attempt in (1, 2):
                call = calls.get((case["name"], world["name"], attempt))
                verdict = _check_call(call, world, case["record"])
                if verdict != "pass":
                    locations.add(f"{case['name']}/{world['name']}")
                if verdict == "fail":
                    failed = True

    decision = "fail" if failed else "review" if locations else "pass"
    return {"decision": decision, "locations": sorted(locations)}

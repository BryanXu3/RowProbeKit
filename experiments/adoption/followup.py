"""Post-hoc pickup replay. Vary one fixture in memory and keep the first study separate."""

import argparse
import json
from copy import deepcopy
from pathlib import Path

from experiments.adoption import replay

RESULT = Path(__file__).with_name("followup.json")
FOCUS = "reader-north/base"
ADDED = "followup-row"


def _focus(policy):
    return next(
        (case, world)
        for case in policy["cases"]
        for world in case["worlds"]
        if f"{case['name']}/{world['name']}" == FOCUS
    )


def _insert(policy, target_index, slot, *, change=False):
    """Move just the target among the old rows, then insert a new ticket at a zero-based slot."""
    edited = deepcopy(policy)
    case, world = _focus(edited)
    rows = world["fixture"]["rows"]
    target = next(row for row in rows if row["token"] == case["record"])
    rows.remove(target)
    rows.insert(target_index, target)
    extra = {**target, "ticket": "Q9", "token": ADDED}
    if change:
        extra["ready"] = not extra["ready"]
    rows.insert(slot, extra)
    tickets = {(r["site"], r["ticket"]) for r in rows}
    if len(tickets) != len(rows) or len({r["token"] for r in rows}) != len(rows):
        raise ValueError("Ticket or observation label collision")
    return edited


def _evidence(policy, snapshot):
    """Project only stable observations from both rounds. Keep all other calls for comparison."""
    case, world = _focus(policy)
    expected = 2 * sum(len(c["worlds"]) for c in policy["cases"])
    keys = {(c["case"], c["world"], c["round"]) for c in snapshot["calls"]}
    if len(keys) != expected or len(snapshot["calls"]) != expected:
        raise ValueError("Incomplete or duplicate calls")
    focus, other = {}, []
    for call in snapshot["calls"]:
        if (call["case"], call["world"]) == (case["name"], world["name"]):
            focus[call["round"]] = (call["result"], call["reply"], call["picked"])
        else:
            other.append(replay._freeze(call))
    if set(focus) != {1, 2} or replay._freeze(focus[1]) != replay._freeze(focus[2]):
        raise ValueError("Missing or inconsistent focus rounds")
    status, reply, picked = focus[1]
    if status != "return" or picked not in ([case["record"]], [ADDED]):
        raise ValueError("Expected a successful response with one observed row")
    return {
        "reply_matches": replay._freeze(reply) == replay._freeze(world["expected"]),
        "picked_target": picked == [case["record"]],
        "picked_added": picked == [ADDED],
    }, sorted(other)


def _measure(policy, observe, graders):
    baseline = observe(deepcopy(policy), "accepted")
    approved, other = _evidence(policy, baseline)
    if not approved["reply_matches"] or not approved["picked_target"]:
        raise ValueError("Baseline disagrees with the policy")
    results = {}
    for build in ("r08", "r16"):
        current = observe(deepcopy(policy), build)
        evidence, rest = _evidence(policy, current)
        if rest != other:
            raise ValueError("Unexpected change outside the focus condition")
        for key, score in graders.items():
            answer = replay._apply(score, policy, baseline, current, False)
            if "exception" in answer or set(answer["locations"]) - {FOCUS}:
                raise ValueError("Unexpected evaluator output")
            evidence[key] = answer
        results[build] = evidence
    return results


def run():
    first = replay.run()
    if replay._freeze(first) != replay._freeze(json.loads(replay.RESULT.read_bytes())):
        raise ValueError("First study differs from its archive")
    plan, observe, graders = replay._components()
    policy = plan()
    case, world = _focus(policy)
    rows = world["fixture"]["rows"]
    original = next(i for i, row in enumerate(rows) if row["token"] == case["record"])

    # Keep the three unrelated rows in their original order. The initial target is first,
    # so also move it past unrelated rows to distinguish first match from first row.
    placements = [
        [_measure(_insert(policy, i, j), observe, graders) for j in range(len(rows) + 1)]
        for i in range(len(rows))
    ]
    scenarios = {
        "original": _measure(policy, observe, graders),
        "same_after": placements[original][original + 1],
        "same_before": placements[original][original],
        "changed_before": _measure(_insert(policy, original, original, change=True), observe, graders),
    }
    # Collapse a placement only if evidence, decisions and locations for both builds match.
    signatures = {replay._freeze(scenarios[k]): k for k in ("same_before", "same_after")}
    if len(signatures) != 2:
        raise ValueError("The two order controls are indistinguishable")
    sweep = []
    for index, outcomes in enumerate(placements):
        slots = {"target_index_before_insert": index, "same_before": [], "same_after": []}
        for slot, result in enumerate(outcomes):
            match = signatures.get(replay._freeze(result))
            if match is None:
                raise ValueError("A placement differs from both order controls")
            slots[match].append(slot)
        sweep.append(slots)
    return {
        "scope": "post_hoc",
        "first_run": {
            "eligible": first["eligible"],
            "outside": first["outside"],
            "r08_outside": first["builds"]["r08"]["outside"],
        },
        "focus": FOCUS,
        "rounds_per_condition": 2,
        "calls_per_build": first["expected_calls"],
        "scenarios": [{"id": key, **result} for key, result in scenarios.items()],
        "same_value_sweep": {
            "original_target_index": original,
            "placements": sum(map(len, placements)),
            "slots_zero_based": sweep,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = run()
    if args.check:
        if replay._freeze(data) != replay._freeze(json.loads(RESULT.read_bytes())):
            raise SystemExit("Post-hoc replay differs from followup.json")
        print("Post-hoc pickup replay matches followup.json")
    else:
        print(json.dumps(data, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()

"""Checks after the first run. Do not add these counts to the frozen comparison."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from experiments.adoption import normalized, replay

HERE = Path(__file__).resolve().parent


def _edits(call):
    # Every row is a mutation of one already observed attempt. The other is
    # untouched. No changes are made to the application or its approved policy.
    yield "omitted", "review", None
    yield "unavailable", "review", {"result": "unknown", "reply": None, "picked": None}
    yield "unobserved", "review", {"picked": None}
    yield "different_row", "fail", {"picked": ["another"]}
    if call["result"] == "return":
        yield "empty", "fail", {"picked": []}
        yield "extra_row", "fail", {"picked": [*call["picked"], "another"]}
        yield "different_type", "fail", {"reply": {**call["reply"], "ready": int(call["reply"]["ready"])}}
        yield "extra_field", "fail", {"reply": {**call["reply"], "extra": True}}
        yield "refused", "fail", {"result": "refuse", "reply": None, "picked": None}
    else:
        yield "returned", "fail", {"result": "return", "reply": {"ready": False}, "picked": None}


def run():
    plan, observe, graders = replay._components()
    graders["normalized"] = normalized.score
    policy = plan()
    accepted = observe(policy, "accepted")
    initial = json.loads(replay.RESULT.read_bytes())
    equal = 0
    for build, item in initial["builds"].items():
        probe = observe(policy, build)
        verdict = replay._apply(normalized.score, policy, accepted, probe, False)
        if (
            verdict != item["expected"]
            or replay._apply(normalized.score, policy, accepted, probe, True) != verdict
        ):
            raise ValueError(f"Normalized adapter diverged on {build}")
        if not item["outside"]:
            equal += 1
    control = observe(policy, "r16")
    outcomes, kinds, correct = Counter(), Counter(), Counter()
    for index, event in enumerate(control["calls"]):
        for name, decision, edit in _edits(event):
            example = deepcopy(control)
            if edit is None:
                del example["calls"][index]
            else:
                example["calls"][index].update(edit)
            gold = {"decision": decision, "locations": [f"{event['case']}/{event['world']}"]}
            for key, grader in graders.items():
                if grader(policy, accepted, example) != gold:
                    raise ValueError(f"Check {key} for {name} at {index}")
                correct[key] += 1
            kinds[name] += 1
            outcomes[decision] += 1
    return {
        "stage": "post-hoc",
        "normalized_scored_replay": equal,
        "normalized_lines": replay.lines(HERE / "normalized.py"),
        "changes_to_one_attempt": sum(outcomes.values()),
        "decisions": dict(outcomes),
        "mutations": dict(kinds),
        "decision_and_locations": dict(correct),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    options = parser.parse_args()
    result = run()
    if options.check and result != json.loads((HERE / "after.json").read_bytes()):
        raise SystemExit("Verify post-hoc counts before reporting")
    print(json.dumps(result, indent=2, sort_keys=True))

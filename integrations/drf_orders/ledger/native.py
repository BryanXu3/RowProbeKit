"""Pair ordinary and observed requests. Score replies with no policy, signal or cache key."""

import json
from collections import Counter
from unittest.mock import patch

from rowprobekit import check_latest, check_latest_version

from ..protocol import require
from .fixture import change_ledger, prepared
from .observe import Origin, capture
from .service import Billing

EVIDENCE = ("full", "id", "hidden")
MISSING = b'{"detail":"No active order."}'


def session(trial, advanced, watched):
    with prepared(trial):
        warm = capture(trial.user(), watched)
        change_ledger(trial, advanced)
        probe = capture(trial.user(probe=True, advanced=advanced), watched)
        return warm, probe


def score(trial, probe, evidence):
    """Score an observed success or absence. Hiding information cannot repair a failure."""
    require(evidence in EVIDENCE, "Unknown evidence setting")
    target = trial.expected
    if probe.status == 404:
        ok = target is None and probe.content == MISSING
        return {
            "reply": "match" if ok else "different",
            "source": "none",
            "version": "none",
            "record": "pass" if ok else "fail",
            "verdict": "pass" if ok else "fail",
        }
    require(probe.status == 200, "Unexpected authorization denial")
    origin = probe.origin
    if probe.event == "hit" and evidence != "full":
        origin = Origin(origin.order) if evidence == "id" else Origin()
    args = {
        "visible": list(trial.visible),
        "source": origin.order,
        "expected": {"pence": target.pence} if target else None,
        "reply": json.loads(probe.content),
    }
    strict = check_latest_version(
        **args, expected_version=trial.version if target else None, source_version=origin.version
    )
    return {**strict, "record": check_latest(**args)["verdict"]}


def validate(observation, expected, version):
    """Check the intervention *after* scoring. Never use this to label missing evidence."""
    hit = observation.event == "hit"
    require(observation.wrote == (observation.event == "miss" and expected is not None), "Bad write")
    if expected is None:
        require(
            observation.status == 404 and observation.content == MISSING and observation.origin == Origin(),
            "Unexpected empty response",
        )
    else:
        require(observation.content == b'{"pence":%d}' % expected.pence, "Unexpected amount")
        require(observation.origin == Origin(expected.order, version), "Unverified fill")
        require(observation.amount == int(not hit), "Unexpected amount query")


def sample(trial, warm, probe):
    """One observed witness with local A/B labels, never the account or order identifier."""

    def describe(alias, version, pence):
        return {"row": "B" if alias == trial.later.order else "A", "version": version, "pence": pence}

    def seen(obs):
        if obs.status == 404:
            return None
        return describe(obs.origin.order, obs.origin.version, json.loads(obs.content)["pence"])

    target = trial.expected
    return {
        "warm": seen(warm),
        "expected": describe(target.order, trial.version, target.pence) if target else None,
        "observed": seen(probe),
    }


def one(trial, advanced, watched_first):
    left = session(trial, advanced, watched_first)
    right = session(trial, advanced, not watched_first)
    (warm, probe), (plain_warm, plain) = (left, right) if watched_first else (right, left)
    require(warm.public == plain_warm.public and probe.public == plain.public, "Observation changed a GET")
    require(warm.event != "hit" and warm.status == 200, "Warm-up did not load one order")
    validate(warm, trial.warm, 1)
    scores = {level: score(trial, probe, level) for level in EVIDENCE}
    full = scores["full"]
    hit = probe.event == "hit"
    validate(probe, trial.warm if hit else trial.expected, 1 if hit else trial.version)
    counts = {
        "requests": 1,
        "hits": int(hit),
        "meta_selects": probe.meta,
        "amount_selects": probe.amount,
        "absent": int(probe.status == 404),
        "reply_fail": int(full["reply"] == "different"),
        "record_fail": int(full["record"] == "fail"),
        "outside": int(full["source"] == "outside"),
        "stale": int(full["source"] == "stale"),
        "version_diff": int(full["version"] == "different"),
    }
    for level, result in scores.items():
        for verdict in ("fail", "review"):
            counts[f"{level}_{verdict}"] = int(result["verdict"] == verdict)
    return counts, sample(trial, warm, probe)


def replay(strategy, trials, signal):
    results = {}
    counts = Counter()
    equal = Counter()
    with patch.object(Billing, "strategy", strategy):
        for index, trial in enumerate(trials):
            row, witness = one(trial, signal == "advanced", index % 2 == 0)
            counts.update(row)
            results.setdefault("example", witness)
            if trial.equal_pair:
                equal.update(row)
                results.setdefault("equal_prices", {"example": witness})
    if equal:
        results["equal_prices"].update(equal)
    return {**counts, **results}

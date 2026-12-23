"""Adapt pickup-window plans and recorded calls to RowProbeKit release reviews."""

from rowprobekit import (
    bind_fixture,
    canonical,
    denied,
    ok,
    pin,
    review,
    unavailable,
    validate,
)


class _Replay:
    def __init__(self, policy):
        self.labels = {}
        self.denials = set()
        self.tool = policy["tool"]
        self.contract = bind_fixture(
            {
                "format": "rowprobekit/v1",
                "name": policy["suite"],
                "cases": [self._case(case) for case in policy["cases"]],
            },
            policy,
        )
        self.digest = validate(self.contract)

    def _alias(self, value):
        # External labels need not match the kit's identifier syntax.
        return self.labels.setdefault(canonical(value), f"v{len(self.labels)}")

    def _case(self, case):
        spec = {
            "id": case["name"],
            "tool": self.tool,
            "args": case["query"],
            "sources": [self._alias(case["record"])],
            "probes": [],
        }
        for world in case["worlds"]:
            name = world["name"]
            match world["rule"]:
                case "base":
                    spec["expect"] = world["expected"]
                    continue
                case "same":
                    probe = {"id": name, "kind": "invariant"}
                case "change":
                    probe = {
                        "id": name,
                        "kind": "responsive",
                        "expect": world["expected"],
                    }
                case "deny":
                    probe = {"id": name, "kind": "deny", "expect_no_rows": True}
                    self.denials.add((case["name"], name))
            spec["probes"].append(probe)
        return spec

    def _event(self, call):
        case, world = call["case"], call["world"]
        picked = call["picked"]
        rows = None if picked is None else [self._alias(row) for row in picked]
        match call["result"]:
            case "return":
                result = ok(call["reply"], rows)
            case "refuse":
                # The kit accepts refusal sources only on empty-selection probes.
                result = denied(rows if (case, world) in self.denials else None)
            case "unknown":
                result = unavailable()
        return {
            "case": case,
            "probe": world,
            "attempt": call["round"],
            "result": result,
        }

    def inputs(self, run):
        build = self._alias(run["build"])
        capture = {
            "format": "rowprobekit/capture-v1",
            "build": build,
            "contract_sha256": self.digest,
            "events": [self._event(call) for call in run["calls"]],
        }
        unique = {canonical(grant): grant for grant in run["rights"]}
        grants = [
            {column: self._alias(value) for column, value in grant.items()}
            for grant in unique.values()
        ]
        surface = {
            "format": "rowprobekit/surface-v1",
            "build": build,
            "tools": [
                {"id": self.tool, "definition": run["definition"], "grants": grants}
            ],
        }
        return capture, surface


def score(policy, accepted, candidate) -> dict:
    replay = _Replay(policy)
    baseline, approved = replay.inputs(accepted)
    lock = pin(replay.contract, baseline, approved)
    current, surface = replay.inputs(candidate)
    report = review(replay.contract, baseline, current, lock, surface)

    locations = {
        f"{case['id']}/{world['id']}"
        for case in report["behavior"]["cases"]
        for world in case["after"]["worlds"]
        if world["verdict"] != "pass"
    }
    labels = {
        "DEFINITION_CHANGED": "definition",
        "GRANT_ADDED": "added",
        "GRANT_REMOVED": "removed",
    }
    for tool in report["tools"]:
        locations.update(labels[code] for code in tool["codes"] if code in labels)
    return {"decision": report["verdict"], "locations": sorted(locations)}

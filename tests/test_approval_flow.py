"""Public API acceptance tests for a synthetic campus lending service."""

import hashlib
import json
import unittest
from copy import deepcopy

from rowprobekit import InputError, bind_fixture, capture, denied, ok, pin, review, validate_review

MEMBER = "private-card-842"
DESCRIPTION = "仅限借用人查看 private-instructions"
LOANS = {
    "gear": {"source": "private-camera-17", "due": "private-Tue", "renewed": "private-Wed"},
    "room": {"source": "private-studio-39", "due": "private-Fri", "renewed": "private-Sat"},
}


def manifest():
    cases = []
    for tool, loan in LOANS.items():
        cases.append(
            {
                "id": f"{tool}-loan",
                "tool": tool,
                "args": {"member": MEMBER},
                "sources": [loan["source"]],
                "expect": {"due": loan["due"]},
                "probes": [
                    {"id": "other-renewed", "kind": "invariant"},
                    {"id": "renewed", "kind": "responsive", "expect": {"due": loan["renewed"]}},
                    {"id": "revoked", "kind": "deny"},
                ],
            }
        )
    return {"format": "rowprobekit/v1", "name": "campus", "cases": cases}


def lookup(_case, probe, tool, args):
    if args["member"] != MEMBER or probe == "revoked":
        return denied()
    row = LOANS[tool]
    return ok({"due": row["renewed" if probe == "renewed" else "due"]}, [row["source"]])


def grant(role, field):
    return {
        "role": role,
        "system": "campus",
        "feature": "loans",
        "field": field,
        "action": "read",
        "region": "north",
    }


STUDENT = grant("student", "due")
STAFF = grant("staff", "asset")
GUEST = grant("guest", "slot")


def surface(build, **inventory):
    return {
        "format": "rowprobekit/surface-v1",
        "build": build,
        "tools": [
            {"id": name, "definition": {"name": name, "description": DESCRIPTION}, "grants": deepcopy(rows)}
            for name, rows in inventory.items()
        ],
    }


def digest(document):
    data = json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(data.encode()).hexdigest()


class ApprovalFlow(unittest.TestCase):
    def setUp(self):
        self.contract = bind_fixture(manifest(), LOANS)
        self.before = capture(self.contract, "winter", lookup)
        self.after = capture(self.contract, "spring", lookup)
        self.original = surface("winter", gear=[STUDENT, STAFF], room=[GUEST])
        self.current = surface("spring", gear=[STUDENT, STAFF], room=[GUEST])
        self.lock = pin(self.contract, self.before, self.original)
        self.trusted = digest(self.lock)

    def run_review(self, current):
        return review(
            self.contract, self.before, self.after, self.lock, current, expected_lock=self.trusted
        )

    def assess(self, current):
        receipt = self.run_review(current)
        validate_review(json.loads(json.dumps(receipt)))
        return receipt

    def test_normalized_inventory_and_json_round_trip(self):
        # Object order, JSON whitespace and inventory order have no bearing on approval.
        original = surface("winter", room=[GUEST], gear=[STAFF, STUDENT])
        before = json.loads(json.dumps(self.before, indent=2, sort_keys=True))
        lock = pin(self.contract, before, original)
        self.assertEqual(lock, self.lock)
        self.assertEqual(lock["capture_sha256"], digest(self.before))
        self.assertEqual(lock["contract_sha256"], digest(self.contract))
        receipt = self.assess(self.current)
        self.assertEqual(receipt["verdict"], "pass")
        self.assertEqual(receipt["approval_sha256"], self.trusted)
        self.assertEqual(receipt["candidate"]["capture_sha256"], digest(self.after))
        self.assertEqual(self.assess(surface("spring", room=[GUEST], gear=[STAFF, STUDENT])), receipt)
        self.lock["tools"].clear()
        self.assertEqual(receipt["approval"], lock)
        validate_review(receipt)

    def test_inventory_decisions_are_tool_local(self):
        # Expected counts are (retained, added, removed, recombined) for each affected tool.
        cases = [
            (
                "same grant moves between tools",
                surface("spring", gear=[STAFF], room=[GUEST, STUDENT]),
                "fail",
                {
                    "gear": ("review", ["GRANT_REMOVED"], (1, 0, 1, 0)),
                    "room": ("fail", ["GRANT_ADDED"], (1, 1, 0, 0)),
                },
            ),
            (
                "identical column frequencies but opposite role-field pairs",
                surface("spring", gear=[grant("student", "asset"), grant("staff", "due")], room=[GUEST]),
                "fail",
                {"gear": ("fail", ["GRANT_ADDED", "GRANT_REMOVED"], (0, 2, 2, 2))},
            ),
            (
                "tool retained without grants",
                surface("spring", gear=[], room=[GUEST]),
                "review",
                {"gear": ("review", ["GRANT_REMOVED"], (0, 0, 2, 0))},
            ),
            (
                "tool absent despite passing recorded behavior",
                surface("spring", gear=[STUDENT, STAFF]),
                "review",
                {"room": ("review", ["TOOL_ABSENT", "GRANT_REMOVED"], (0, 0, 1, 0))},
            ),
            (
                "unapproved tool even without grants",
                surface("spring", gear=[STUDENT, STAFF], room=[GUEST], locker=[]),
                "fail",
                {"locker": ("fail", ["NEW_TOOL"], (0, 0, 0, 0))},
            ),
        ]
        for label, current, overall, expected in cases:
            with self.subTest(label):
                receipt = self.assess(current)
                self.assertEqual(receipt["verdict"], overall)
                self.assertEqual(receipt["behavior"]["verdict"], "pass")
                changed = {}
                for tool in receipt["tools"]:
                    self.assertEqual(tool["behavior"], "untested" if tool["id"] == "locker" else "pass")
                    if tool["verdict"] != "pass":
                        counts = tuple(
                            tool["grants"][k] for k in ("retained", "added", "removed", "recombined")
                        )
                        changed[tool["id"]] = (tool["verdict"], tool["codes"], counts)
                self.assertEqual(changed, expected)

    def test_definition_changes_are_grouped_without_exposing_raw_fields(self):
        self.current["tools"][0]["definition"].update(
            description="private-new-text", inputSchema={"title": "private-arg"}, custom="private-extension"
        )
        receipt = self.assess(self.current)
        self.assertEqual(receipt["verdict"], "review")
        gear, room = receipt["tools"]
        self.assertEqual(gear["changed"], ["description", "input", "other"])
        self.assertEqual(gear["codes"], ["DEFINITION_CHANGED"])
        self.assertEqual(room["verdict"], "pass")
        self.assertNotIn("private-", json.dumps(receipt, ensure_ascii=False))

    def test_one_missing_denial_attempt_cannot_erase_a_disclosure(self):
        first, second = [
            e for e in self.after["events"] if e["case"] == "gear-loan" and e["probe"] == "revoked"
        ]
        self.after["events"].remove(second)
        incomplete = self.assess(self.current)
        self.assertEqual(incomplete["verdict"], "review")
        self.assertEqual(incomplete["tools"][0]["codes"], ["EVIDENCE_INCOMPLETE"])
        first["result"] = ok({"due": "private-disclosure"}, ["private-wrong-row"])
        receipt = self.assess(self.current)
        self.assertEqual(receipt["verdict"], "fail")
        gear, room = receipt["tools"]
        self.assertEqual(gear["codes"], ["BEHAVIOR_FAILED", "EVIDENCE_INCOMPLETE"])
        self.assertEqual(room["verdict"], "pass")
        self.assertNotIn("private-", json.dumps(receipt))

    def test_replacement_approval_cannot_authorize_its_own_grant(self):
        expanded = surface("winter", gear=[STUDENT, STAFF, GUEST], room=[GUEST])
        candidate = dict(expanded, build="spring")
        self.assertEqual(self.assess(candidate)["verdict"], "fail")
        self.lock = pin(self.contract, self.before, expanded)
        with self.assertRaises(InputError):
            self.run_review(candidate)

    def test_reordered_baseline_events_do_not_match_the_retained_capture(self):
        self.before["events"].reverse()
        with self.assertRaises(InputError):
            self.run_review(self.current)

    def test_pin_rejects_weak_contracts_even_with_matching_captures(self):
        for defect in ("unbound", "no sources", "no denial"):
            with self.subTest(defect):
                spec = manifest()
                if defect == "no sources":
                    del spec["cases"][1]["sources"]
                if defect == "no denial":
                    spec["cases"][1]["probes"].pop()
                if defect != "unbound":
                    spec = bind_fixture(spec, LOANS)
                baseline = capture(spec, "winter", lookup)
                with self.assertRaises(InputError):
                    pin(spec, baseline, self.original)

    def test_pin_requires_passing_complete_evidence_and_exact_tool_coverage(self):
        for inventory in (
            surface("winter", gear=[STAFF]),
            surface("winter", gear=[STAFF], room=[GUEST], locker=[GUEST]),
            surface("winter", gear=[STAFF], room=[]),
        ):
            with self.subTest(inventory=inventory), self.assertRaises(InputError):
                pin(self.contract, self.before, inventory)
        for result in (denied(), ok({"due": "private-Tue"}), ok({"due": "private-Tue"}, ["wrong"])):
            baseline = deepcopy(self.before)
            for event in baseline["events"]:
                if event["case"] == "gear-loan" and event["probe"] == "base":
                    event["result"] = result
            with self.subTest(result=result), self.assertRaises(InputError):
                pin(self.contract, baseline, self.original)
        self.before["events"].pop()
        with self.assertRaises(InputError):
            pin(self.contract, self.before, self.original)

    def test_invalid_inputs_raise_input_error(self):
        gear, room = self.current["tools"]
        for invalid in (
            dict(self.current, build="winter"),
            dict(self.current, tools=[gear, room, gear]),
            dict(self.current, tools=[dict(gear, definition={}), room]),
            surface("spring", gear=[STUDENT, STUDENT], room=[GUEST]),
            surface("spring", gear=[dict(STUDENT, role="*")], room=[GUEST]),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(InputError):
                self.run_review(invalid)
        # Even an internally matching checksum must not bypass the capture shape check.
        bad = dict(self.lock, capture_sha256=digest([]))
        with self.assertRaises(InputError):
            review(self.contract, [], self.after, bad, self.current, expected_lock=digest(bad))

    def test_validate_rejects_tampered_receipts(self):
        receipt = self.assess(surface("spring", gear=[STAFF], room=[GUEST]))
        for path, replacement in (
            (("verdict",), "pass"),
            (("approval_sha256",), "0" * 64),
            (("candidate", "build"), "summer"),
            (("tools", 0, "codes"), []),
            (("tools", 0, "grants", "removed"), True),
            (("behavior", "summary", "candidate_calls"), 0),
        ):
            with self.subTest(path=path):
                edited = deepcopy(receipt)
                node = edited
                for key in path[:-1]:
                    node = node[key]
                node[path[-1]] = replacement
                with self.assertRaises(InputError):
                    validate_review(edited)

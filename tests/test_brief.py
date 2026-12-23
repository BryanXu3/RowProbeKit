"""Exercise the brief with synthetic observations, including incomplete pairs."""

import unittest
from copy import deepcopy

from rowprobekit import (
    InputError,
    bind_fixture,
    capture,
    compare,
    denied,
    format_brief,
    observed,
    ok,
    pin,
    review,
    unavailable,
)

TARGET, OTHER = "private-target", "private-other"
VALUE, EDIT = {"private-state": "private-open"}, {"private-state": "private-closed"}


def runs(version=3):
    refusal = {"id": "blocked", "kind": "deny"}
    if version >= 2:
        refusal["expect_no_rows"] = True
    case = {
        "id": "ticket",
        "tool": "lookup",
        "args": {"private-query": "SELECT * FROM private_records"},
        "expect": VALUE,
        "sources": [TARGET],
        "probes": [
            {"id": "noise", "kind": "invariant"},
            {"id": "edit", "kind": "responsive", "expect": EDIT},
            refusal,
        ],
    }
    if version == 3:
        case["track_fetches"] = True
    plan = bind_fixture({"format": "rowprobekit/v1", "name": "desk", "cases": [case]}, [TARGET, OTHER])

    def handler(_case, probe, _tool, _args):
        if probe == "blocked":
            return observed(denied(), []) if version == 3 else denied([] if version == 2 else None)
        value = EDIT if probe == "edit" else VALUE
        return observed(ok(value), [TARGET]) if version == 3 else ok(value, [TARGET])

    return plan, capture(plan, "winter", handler), capture(plan, "spring", handler)


def replace(run, probe, first, second):
    for event in run["events"]:
        if event["probe"] == probe:
            event["result"] = (first, second)[event["attempt"] - 1]
    run["events"] = [event for event in run["events"] if event["result"] is not None]


def surface(build):
    grant = dict.fromkeys(("role", "system", "feature", "field", "action", "region"), "private-grant")
    tool = {"id": "lookup", "definition": {"description": "private-description"}, "grants": [grant]}
    return {"format": "rowprobekit/surface-v1", "build": build, "tools": [tool]}


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.plan, self.before, self.after = runs()

    def report(self):
        return compare(self.plan, self.before, self.after)

    def receipt(self, candidate):
        approval = pin(self.plan, self.before, surface("winter"))
        return review(self.plan, self.before, self.after, approval, candidate)

    def test_group_same_selection_error_across_conditions_but_keep_refusal_separate(self):
        extra = observed(ok(VALUE), [TARGET, OTHER])
        for probe in ("base", "noise"):
            replace(self.after, probe, extra, observed(ok(VALUE), [TARGET]))
        replace(self.after, "blocked", observed(denied(), [None]), observed(denied(), []))
        report = self.report()
        original = deepcopy(report)
        text = format_brief(report, limit=2)
        self.assertIn("FAIL · `desk` · `winter` → `spring`", text)
        self.assertIn("Output matched, extra rows fetched · `SOURCE_MISMATCH` ×2", text)
        self.assertIn("`lookup` / `ticket` / `base`", text)
        self.assertIn("Attempt 1 ok, rows 2, target keys 1/1, other keys 1", text)
        self.assertIn("Attempt 2 ok, rows 1, target keys 1/1", text)
        self.assertIn("Rows fetched before refusal", text)
        self.assertIn("`blocked`", text)
        self.assertIn("Expected 0 rows · Attempt 1 denied, rows 1", text)
        self.assertIn("Attempt 2 denied, rows 0", text)
        self.assertNotIn("private", text)
        self.assertNotIn("SELECT", text)
        self.assertNotIn(report["contract_sha256"], text)
        self.assertEqual(text, format_brief(report))
        self.assertEqual(report, original)
        brief = format_brief(report, language="zh", limit=1)
        self.assertIn("多取了目标以外的行", brief)
        self.assertIn("共 2 组问题，列出其中 1 组", brief)
        self.assertNotIn("`blocked`", brief)
        self.assertIn("拒绝前已取行", format_brief(report, language="zh", limit=20))

    def test_missing_unobserved_and_partial_zero_have_different_meanings(self):
        replace(self.after, "base", None, ok(VALUE))
        replace(self.after, "blocked", observed(denied(), [], complete=False), observed(denied(), []))
        text = format_brief(self.report())
        self.assertIn("Attempt 1 missing call · Attempt 2 ok, rows unobserved", text)
        self.assertIn("REVIEW · `desk`", text)
        self.assertNotIn("**FAIL**", text)
        text = format_brief(self.report(), language="zh")
        self.assertIn("第 1 轮 缺少调用 · 第 2 轮 ok，未观测取行", text)
        self.assertIn("第 1 轮 denied，0 行，观测不完整 · 第 2 轮 denied，0 行", text)

    def test_failure_despite_unknown_reply_has_priority_over_review(self):
        replace(self.after, "base", observed(unavailable(), [OTHER], complete=False), None)
        report = self.report()
        text = format_brief(report, limit=1)
        self.assertIn("Issue groups 1 FAIL / 3 REVIEW", text)
        self.assertIn("Reply unresolved, row mismatch observed", text)
        self.assertIn("Attempt 1 unavailable, rows 1, partial", text)
        self.assertIn("Attempt 2 missing call", text)
        self.assertIn("Showing 1 of 4 issue groups", text)
        self.assertNotIn("**REVIEW**", text)
        self.assertIn("**REVIEW**", format_brief(report))
        self.assertIn("回复未定", format_brief(report, language="zh"))

    def test_repeated_target_is_not_an_extra_key(self):
        repeated = observed(ok(VALUE), [TARGET, TARGET])
        replace(self.after, "base", repeated, repeated)
        self.assertIn("PASS · `desk`", format_brief(self.report()))
        replace(self.after, "noise", observed(ok(VALUE), []), repeated)
        text = format_brief(self.report())
        self.assertIn("Target keys missing", text)
        self.assertNotIn("extra rows", text)

    def test_legacy_reports_never_invent_attempt_counts(self):
        for version in (1, 2):
            plan, before, after = runs(version)
            replace(after, "edit", ok(VALUE, [TARGET]), ok(VALUE, [TARGET]))
            if version == 2:
                replace(after, "blocked", denied([OTHER]), denied([]))
            report = compare(plan, before, after)
            text = format_brief(report)
            self.assertIn("`RESPONSIVE_STUCK`", text)
            self.assertEqual("Rows selected before refusal" in text, version == 2)
            self.assertNotIn("Attempt 1", text)
            self.assertNotIn("private", text)

    def test_old_selection_evidence_does_not_imply_fetch_counts(self):
        plan, before, after = runs(2)
        reply = ok(VALUE, [OTHER])
        replace(after, "blocked", reply, reply)
        report = compare(plan, before, after)
        self.assertIn("Rows selected under a zero-row rule", format_brief(report))
        self.assertNotIn("fetched", format_brief(report))
        self.assertIn("实际选中了记录", format_brief(report, language="zh"))
        self.assertNotIn("取行数", format_brief(report, language="zh"))

    def test_baseline_gap_holds_a_passing_candidate_but_an_old_failure_can_be_fixed(self):
        replace(self.before, "base", None, observed(ok(VALUE), [TARGET]))
        text = format_brief(self.report())
        self.assertIn("REVIEW · `desk`", text)
        self.assertIn("Candidate passed 1/1", text)
        self.assertIn("Baseline · A scheduled call is missing", text)
        self.plan, self.before, self.after = runs()
        replace(self.before, "base", observed(ok(VALUE), [OTHER]), observed(ok(VALUE), [OTHER]))
        text = format_brief(self.report())
        self.assertIn("PASS · `desk`", text)
        self.assertIn("Fixed 1", text)
        self.assertNotIn("`SOURCE_MISMATCH`", text)

    def test_release_decision_survives_passing_behavior_and_hides_grants(self):
        current = surface("spring")
        tool = current["tools"][0]
        tool["definition"]["description"] = "private-new"
        text = format_brief(self.receipt(current))
        self.assertIn("REVIEW · `desk`", text)
        self.assertIn("Behavior PASS", text)
        self.assertIn("`DEFINITION_CHANGED` · `lookup` · `description`", text)
        tool["grants"].append({**tool["grants"][0], "role": "private-reviewer"})
        receipt = self.receipt(current)
        text = format_brief(receipt, language="zh", limit=1)
        self.assertIn("FAIL · `desk`", text)
        self.assertIn("行为 PASS", text)
        self.assertIn("新增授权 · `GRANT_ADDED` · `lookup` · +1 / −0", text)
        self.assertNotIn("private", text)
        self.assertNotIn(receipt["approval_sha256"], text)

    def test_release_inventory_can_add_an_untested_tool_and_drop_an_approved_one(self):
        current = surface("spring")
        current["tools"][0].update(id="archive", grants=[])
        text = format_brief(self.receipt(current))
        self.assertIn("FAIL · `desk`", text)
        self.assertIn("`NEW_TOOL` · `archive` · behavior untested", text)
        self.assertIn("`TOOL_ABSENT` · `lookup`", text)
        self.assertIn("`GRANT_REMOVED` · `lookup` · +0 / −1", text)

    def test_required_coverage_reports_the_gap_without_showing_grant_dimensions(self):
        original = surface("winter")
        grants = original["tools"][0]["grants"]
        grants.append({**grants[0], "field": "private-second"})
        coverage = {
            "format": "rowprobekit/coverage-v1",
            "mode": "require",
            "contract_sha256": self.before["contract_sha256"],
            "links": [{"case": "ticket", "tool": "lookup", "grants": grants[:1]}],
        }
        approval = pin(self.plan, self.before, original, coverage=coverage)
        receipt = review(self.plan, self.before, self.after, approval, dict(original, build="spring"))
        text = format_brief(receipt)
        self.assertIn("REVIEW · `desk`", text)
        self.assertIn("`GRANT_UNTESTED` · `lookup` · 1 unlinked", text)
        self.assertNotIn("private", text)

    def test_forged_enriched_and_raw_documents_are_rejected_before_formatting(self):
        receipt = self.receipt(surface("spring"))
        receipt["tools"][0]["codes"] = ["private-finding"]
        enriched = self.report()
        enriched["cases"][0]["before"]["worlds"][-1]["fetches"][1]["keys"] = [TARGET]
        for bad in (
            None,
            [],
            "private-path",
            self.before,
            self.plan,
            receipt,
            enriched,
            dict(self.report(), verdict="fail"),
            dict(self.report(), suite="private-path/`"),
            dict(self.report(), format="private-unknown"),
        ):
            with self.assertRaises(InputError) as error:
                format_brief(bad, limit=1)
            self.assertNotIn("private", str(error.exception))

    def test_strict_options(self):
        report = self.report()
        for option, values in (
            ("language", ("private-lang", [], None, 1, "ZH")),
            ("limit", (False, True, 0, -1, 21, 1.0, "private-limit", None, [])),
        ):
            for value in values:
                with self.assertRaises(InputError) as error:
                    format_brief(report, **{option: value})
                self.assertNotIn("private", str(error.exception))

"""Offline Playwright acceptance for release receipts and the two coverage studies."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

from playwright.sync_api import expect

from rowprobekit import (
    bind_fixture,
    capture,
    denied,
    fingerprint,
    ok,
    pin,
    review,
    save_report,
    save_review,
    validate,
    validate_review,
)
from rowprobekit.receipts import json_document

ROOT = Path(__file__).resolve().parents[1]


def _two_tools(*, wide=False):
    """Build an unrelated receipt without relying on the bundled MCP samples."""

    def name(text):
        return text.ljust(48, "q") if wide else text

    def alias(what):
        return {k: name(what + k) for k in ("role", "system", "feature", "field", "action", "region")}

    cases = []
    tools = []
    links = []
    for code in ("alpha", "beta"):
        title = name(code)
        cases.append(
            {
                "id": title,
                "tool": title,
                "args": {"secret": "hidden-input"},
                "expect": {"x": "hidden-result"},
                "sources": ["hidden-row"],
                "probes": [
                    {"id": name("other"), "kind": "invariant"},
                    {"id": name("own"), "kind": "responsive", "expect": {"x": "hidden-update"}},
                    {"id": name("revoked"), "kind": "deny", "expect_no_rows": True},
                ],
            }
        )
        tools.append(
            {"id": title, "definition": {"description": "hidden-definition"}, "grants": [alias(code)]}
        )
        links.append({"case": title, "tool": title, "grants": [alias(code)]})
    contract = bind_fixture(
        {"format": "rowprobekit/v1", "name": name("probe"), "cases": cases}, ["hidden-fixture"]
    )

    def observe(_c, p, _t, _a):
        if p == name("revoked"):
            return denied([])
        return ok({"x": "hidden-update" if p == name("own") else "hidden-result"}, ["hidden-row"])

    accepted, candidate = [capture(contract, name(v), observe) for v in ("accepted", "proposed")]
    baseline = {"format": "rowprobekit/surface-v1", "build": accepted["build"], "tools": tools}
    mapping = {
        "format": "rowprobekit/coverage-v1",
        "mode": "require",
        "links": links,
        "contract_sha256": validate(contract),
    }
    lock = pin(contract, accepted, baseline, coverage=mapping)
    now = deepcopy(baseline)
    now["build"] = candidate["build"]
    now["tools"][1]["grants"].extend([alias("new" + str(i)) for i in range(9)])
    now["tools"].append({"id": "unowned", "definition": {"name": "virtual"}, "grants": []})
    return review(contract, accepted, candidate, lock, now)


def _verify_title(page, verdict):
    expect(page.locator(".rvTitle .pill")).to_have_class("pill " + verdict)


def _file(tab, content):
    tab.locator("#rvFile").set_input_files(
        {"name": "review.json", "mimeType": "application/json", "buffer": content}
    )


def _load(tab, report):
    tab.locator('[data-rv="open"]').click()
    _file(tab, json_document(report).encode())
    expect(tab.locator("#rvOpen")).not_to_be_visible()
    _verify_title(tab, report["verdict"])
    expect(tab.locator('[data-rv="reset"]')).to_be_visible()


def _verify_browser_reader(page, study):
    reports = [*study["reviews"].values(), *(r for s in study["coverage"].values() for r in s.values())]
    for r in reports:
        validate_review(r)
    result = page.evaluate(
        """async reports=>{
      const verdicts=[];
      for(const r of reports)verdicts.push((await readReview(JSON.stringify(r))).verdict);
      return verdicts;
    }""",
        reports,
    )
    assert result == [r["verdict"] for r in reports]
    # Changing a count, the approval bytes, presence of a case, or a per-tool
    # outcome must not produce an accepted review in the drop area.
    broken = []
    for reason in ("count", "code", "unknown", "response", "checksum", "orphan", "mixed", "sum", "rule"):
        data = deepcopy(study["reviews"]["late"])
        if reason == "count":
            data["tools"][0]["grants"]["retained"] = 6
        if reason == "code":
            data["tools"][0]["codes"].clear()
        if reason == "unknown":
            data["candidate"]["tools"][0]["alias"] = "hidden-injection"
        if reason == "response":
            data["behavior"]["cases"][0]["after"]["worlds"][-1]["status"] = "ok"
        if reason == "checksum":
            data["approval_sha256"] = "0" * 64
        if reason == "orphan":
            data["approval"]["coverage"]["links"][0]["case"] = "unknown"
            data["approval_sha256"] = fingerprint(data["approval"])
        if reason == "mixed":
            data["behavior"]["format"] = "rowprobekit/report-v1"
        if reason == "sum":
            data["tools"][0]["coverage"]["linked"] = True
        if reason == "rule":
            del data["behavior"]["cases"][0]["before"]["worlds"][-1]["expect_no_rows"]
        broken.append(json_document(data))
    broken.append('{"format": "old",' + json_document(reports[0])[1:])
    failed = page.evaluate(
        """async texts=>{
      const accepted=[];
      for(const [i,t] of texts.entries()){
        try{await readReview(t);accepted.push(i);}catch{}
      }
      return accepted;
    }""",
        broken,
    )
    if failed:
        raise AssertionError(f"Accepted altered receipts {failed}")


def test_release(page, tmp, failures, folder, inspect, widths):
    study = json.loads((ROOT / "site/dispatch.json").read_text(encoding="utf-8"))
    root = (ROOT / "index.html").as_uri()
    page.goto(root + "#view=release&release=hidden")
    expect(page.locator("#releaseDesk")).to_be_visible()
    _verify_browser_reader(page, study)
    for lang in ("zh", "en"):
        if lang == "en":
            page.locator("#lang").click()
        for width in widths:
            inspect(page, "release-" + lang, width, failures, folder)
    page.locator("#lang").click()
    page.set_viewport_size({"width": 1280, "height": 850})
    for sample, record in study["reviews"].items():
        page.locator('[data-rv="scenario"]').click()
        page.locator(f'#rvScenario [data-rv-sample="{sample}"]').click()
        _verify_title(page, record["verdict"])
        expect(page.locator(".rvVersion code").last).to_have_text(sample)
        for panel in ("definition", "grants", "behavior"):
            page.locator(f'[data-rv-tab="{panel}"]').click()
            expect(page.locator(f'[data-rv-tab="{panel}"]')).to_have_attribute("aria-pressed", "true")
            if sample in ("expanded", "declaration", "late"):
                inspect(page, f"{sample}-{panel}", 320, failures, folder, capture=False)
                page.set_viewport_size({"width": 1280, "height": 850})
        expect(page.locator(".rvCell")).to_have_count(16)
        if sample in ("late", "unseen"):
            expect(page.locator("#rvDetail")).to_contain_text(
                "SOURCE_MISMATCH" if sample == "late" else "SOURCE_MISSING"
            )
        if sample == "hidden":
            expect(page.locator(".rvCell.fail")).to_have_count(12)
            page.locator('[data-rv-cell="2-3"]').focus()
            page.keyboard.press("Enter")
            expect(page.locator("#rvDetail")).to_contain_text("东区调度")
            expect(page.locator("#rvDetail .pill")).to_have_class("pill pass")
    page.locator('[data-rv="experiment"]').click()
    for fault in ("audit_region", "audit_field", "compatible"):
        page.locator("#rvFault").select_option(fault)
        for phase, rows in study["coverage"].items():
            page.locator(f'[data-rv-phase="{phase}"]').click()
            r = rows[fault]
            _verify_title(page, r["verdict"])
            expect(page.locator(".rvCell")).to_have_count(
                r["behavior"]["summary"]["expected_calls_per_build"] // 2
            )
            if phase == "boundary":
                expect(page.locator(".rvNoTest")).to_have_count(4)
                if fault == "audit_region":
                    expect(page.locator('[data-rv-cell="4-4"]')).to_have_attribute("aria-pressed", "true")
                    expect(page.locator("#rvDetail")).to_contain_text("DENIAL_NOT_ENFORCED")
                    for lang in ("zh", "en"):
                        for width in widths:
                            inspect(page, "boundary-" + lang, width, failures, folder)
                        page.locator("#lang").click()
                    page.set_viewport_size({"width": 1280, "height": 850})
    page.locator('[data-rv="experiment"]').click()
    page.locator('[data-rv="hash"]').click()
    expect(page.locator("#rvHash")).to_contain_text(study["reviews"][sample]["approval_sha256"])
    page.keyboard.press("Escape")
    expect(page.locator('[data-rv="hash"]')).to_be_focused()
    custom = _two_tools()
    assert custom["behavior"]["verdict"] == "pass"
    _load(page, custom)
    expect(page.locator("#rvTool")).to_have_value("1")
    expect(page.locator(".rvGrants")).to_be_visible()
    page.locator(".rvGrants .acPager button").last.click()
    expect(page.locator(".rvGrants .acRows button")).to_have_count(3)
    page.locator("#rvTool").select_option("0")
    expect(page.locator(".rvCell.pass")).to_have_count(4)
    _verify_title(page, "fail")
    page.locator("#rvTool").select_option("2")
    page.locator('[data-rv-tab="behavior"]').click()
    expect(page.locator(".deskEmpty")).to_be_visible()
    with page.expect_download() as export:
        page.locator('[data-rv="download"]').click()
    assert json.loads(export.value.path().read_bytes()) == custom
    page.locator('[data-rv="open"]').click()
    for bad in (
        b"",
        b"\xff",
        b'{"format":"rowprobekit/capture-v1","data":"sensitive-private-text"}',
        json_document(dict(custom, verdict="pass")).encode(),
    ):
        _file(page, bad)
        expect(page.locator("#rvError")).not_to_be_empty()
        expect(page.locator("#rvOpen")).not_to_contain_text("sensitive-private-text")
        expect(page.locator("#rvOpen")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#rvTool")).to_have_value("2")
    page.locator('[data-rv="reset"]').click()
    expect(page.locator('[data-rv="scenario"]')).to_be_visible()
    wide = _two_tools(wide=True)
    url = save_review(wide, tmp / "standalone-review")
    assert "hidden-input" not in url.read_text()
    page.goto(url.as_uri())
    _verify_title(page, "fail")
    for panel in ("grants", "behavior", "definition"):
        page.locator(f'[data-rv-tab="{panel}"]').click()
        for width in widths:
            inspect(page, "long-release-" + panel, width, failures, folder, capture=False)
    page.set_viewport_size({"width": 1280, "height": 850})
    _load(page, study["reviews"]["late"])
    expect(page.locator("#rvDetail")).to_contain_text("SOURCE_MISMATCH")
    page.locator('[data-rv="reset"]').click()
    expect(page.locator("#rvTool")).to_be_visible()
    ordinary = save_report(study["reviews"]["late"]["behavior"], tmp / "ordinary-refusal")
    page.goto(ordinary.as_uri())
    page.locator("#decision").click()
    expect(page.locator("#overall")).to_contain_text("拒绝场景的选中行")
    page.keyboard.press("Escape")
    page.locator('.matrix [data-probe="withdrawn"]').click()
    expect(page.locator("main")).to_contain_text("违反空集要求")
    page.goto("about:blank")

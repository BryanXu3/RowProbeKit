"""Offline acceptance for the five synthetic pickup release reviews."""

import json
import re
from copy import deepcopy
from pathlib import Path

from playwright.sync_api import expect

from rowprobekit import save_review, validate_review

ROOT = Path(__file__).resolve().parents[1]
KEYS = ["control", "filter", "late", "exact_no_text", "filter_no_text"]
STATUS = {"ok": "返回", "denied": "拒绝", "unavailable": "不可用"}


def _file(page, receipt):
    page.locator("#rvFile").set_input_files(
        {"name": "review.json", "mimeType": "application/json", "buffer": json.dumps(receipt).encode()}
    )


def _export(page, receipt):
    with page.expect_download() as export:
        page.locator('[data-rv="download"]').click()
    assert json.loads(export.value.path().read_bytes()) == receipt


def _rounds(page, case, column):
    """Read both builds from the visible tables, including unavailable replies."""
    world = case["after"]["worlds"][column]
    expect(page.locator("#rvDetail .rvClue code")).to_have_text(world["id"])
    expect(page.locator("#rvDetail .pill")).to_have_class("pill " + world["verdict"])
    assert page.locator("#rvDetail .rvCode").all_text_contents() == world["codes"]
    for side in ("before", "after"):
        rows = page.locator(f'.fetchTable[data-side="{side}"] tbody tr')
        expected = case[side]["worlds"][column]["fetches"]
        assert rows.count() == len(expected) == 2
        for i, event in enumerate(expected):
            assert rows.nth(i).locator("th,td").all_inner_texts() == [
                f"{i + 1:02d}",
                STATUS[event["status"]],
                *(str(event[key]) for key in ("count", "matched", "other", "unknown")),
            ]


def _generic(page, receipt):
    """An imported copy has the same names as the demo and no fixture context."""
    expect(page.locator(".rvSuites,.rvCandidates,.rvChannel,[data-return-sqlite]")).to_have_count(0)
    expect(page.locator("#releaseDesk")).not_to_contain_text(re.compile("Q3|Q9|漏了单号|文本通道|审计角色"))
    expect(page.locator(".rvVersion code").last).to_have_text(receipt["candidate"]["build"])
    expect(page.locator(".rvCompact .rvCell")).to_have_count(7)
    _rounds(page, receipt["behavior"]["cases"][0], 0)
    _export(page, receipt)


def test_pickup(page, tmp, failures, folder, inspect, widths):
    """Exercise sample selection, per-attempt evidence and local review isolation."""
    receipts = json.loads((ROOT / "site/pickup-reviews.json").read_bytes())
    assert set(receipts) == set(KEYS)
    root = (ROOT / "index.html").as_uri()
    page.goto("about:blank")
    page.goto(root + "#view=release&pickup=filter")
    expect(page.locator('[data-rv-suite="pickup"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator(".rvPickupTitle h1")).to_contain_text("Q9")
    expect(page.locator(".rvChannel")).to_contain_text("MCP 协议")
    expect(page.locator("[data-rv-pickup]")).to_have_count(5)
    page.set_viewport_size({"width": 1280, "height": 900})
    for key in KEYS:
        receipt = receipts[key]
        validate_review(receipt)
        choice = page.locator(f'[data-rv-pickup="{key}"]')
        choice.press("Enter")
        expect(choice).to_be_focused()
        expect(choice).to_have_attribute("aria-pressed", "true")
        expect(page.locator(".rvTitle .pill")).to_have_class("pill " + receipt["verdict"])
        expect(page.locator("[data-return-sqlite]")).to_have_attribute("data-return-sqlite", key)
        case = receipt["behavior"]["cases"][0]
        worlds = case["after"]["worlds"]
        mismatch = sum(w["source"] == "different" for w in worlds)
        expect(choice.locator("span").nth(1)).to_have_text(f"{mismatch}/7")
        expect(choice).to_contain_text("无法确认" if "no_text" in key else "7/7 相同")
        expect(page.locator(".rvConditions .rvCell")).to_have_count(7)
        first = 6 if key == "late" else 0
        expect(page.locator(f'[data-rv-cell="0-{first}"]')).to_have_attribute("aria-pressed", "true")
        for i, world in enumerate(worlds):
            button = page.locator(f'[data-rv-cell="0-{i}"]')
            button.click()
            expect(button).to_have_attribute("aria-pressed", "true")
            expect(button.locator(".value")).to_contain_text(
                "不确定" if world["value"] == "unknown" else "符合"
            )
            expect(button.locator(".source")).to_contain_text(
                "不符" if world["source"] == "different" else "符合"
            )
            _rounds(page, case, i)
        _export(page, receipt)

    page.locator('[data-rv-cell="0-1"]').click()
    expect(page).to_have_url(re.compile(r"view=release&pickup=filter_no_text&panel=behavior&cell=0-1$"))
    page.reload()
    expect(page.locator('[data-rv-cell="0-1"]')).to_have_attribute("aria-pressed", "true")
    for lang in ("zh", "en"):
        for width in widths:
            inspect(page, "pickup-" + lang, width, failures, folder)
            if page.locator(".rvConditions .evidenceMark span").evaluate_all(
                "(els)=>els.some(el=>el.clientHeight>parseFloat(getComputedStyle(el).lineHeight)+1)"
            ):
                failures.append(["pickup-" + lang, width, "Wrapped status word"])
        page.locator("#lang").click()
    page.set_viewport_size({"width": 1280, "height": 900})
    for panel in ("definition", "grants"):
        page.locator(f'[data-rv-tab="{panel}"]').click()
        expect(page.locator("#releaseDesk")).not_to_contain_text("审计角色")
        inspect(page, "pickup-" + panel, 320, failures, folder, capture=False)
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator('[data-rv="hash"]').click()
    expect(page.locator("#rvHash")).to_contain_text(receipts["filter"]["approval_sha256"])
    page.keyboard.press("Escape")

    # Both suites contain a "late" build. Keep the last selection of each one.
    page.locator('[data-rv-suite="dispatch"]').click()
    page.locator('[data-rv="scenario"]').click()
    page.locator('#rvScenario [data-rv-sample="late"]').click()
    page.locator('[data-rv-suite="pickup"]').click()
    expect(page.locator(".rvVersion code").last).to_have_text("filter_no_text")
    page.locator('[data-rv-pickup="late"]').click()
    expect(page.locator(".rvCell")).to_have_count(7)
    page.locator('[data-rv-suite="dispatch"]').click()
    expect(page.locator(".rvVersion code").last).to_have_text("late")
    expect(page.locator(".rvCell")).to_have_count(16)
    page.locator('[data-rv-suite="pickup"]').click()
    expect(page.locator(".rvCell")).to_have_count(7)

    local = receipts["filter_no_text"]
    page.locator('[data-rv="open"]').click()
    damaged = deepcopy(local)
    damaged["behavior"]["cases"][0]["after"]["worlds"][0]["fetches"][0]["count"] = 0
    _file(page, damaged)
    expect(page.locator("#rvError")).not_to_be_empty()
    _file(page, local)
    expect(page.locator('[data-rv="reset"]')).to_be_visible()
    expect(page).to_have_url(re.compile(r"#view=release$"))
    _generic(page, local)
    page.locator('.tabs [data-view="access"]').click()
    page.locator('.tabs [data-view="release"]').click()
    _generic(page, local)
    page.locator('[data-rv="reset"]').click()
    expect(page.locator('[data-rv-pickup="late"]')).to_have_attribute("aria-pressed", "true")
    expect(page.locator('[data-rv-cell="0-6"]')).to_have_attribute("aria-pressed", "true")

    path = save_review(local, tmp / "standalone-pickup")
    page.goto(path.as_uri() + "#view=release&pickup=filter")
    _generic(page, local)
    for width in widths:
        inspect(page, "standalone-pickup", width, failures, folder, capture=False)
    page.goto("about:blank")

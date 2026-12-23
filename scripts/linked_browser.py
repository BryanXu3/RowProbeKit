"""Exercise the lab / retail report round trip in the offline browser suite."""

import json
import re
from pathlib import Path

from playwright.sync_api import expect

from rowprobekit.wire import validate_report


def _export(page):
    with page.expect_download() as download:
        page.locator("#export").click()
    return json.loads(Path(download.value.path()).read_bytes())


def _check_pairs(page, report):
    pairs = page.evaluate("JSON.parse(document.querySelector('#data').textContent).study.pairs")
    if len(pairs) != 16 or report["summary"]["cases"] != 16:
        raise AssertionError("Expected the entire retail replay")
    for pair, case in zip(pairs, report["cases"], strict=True):
        if pair["id"] != case["id"]:
            raise AssertionError("Retail case order changed")
        page.locator(f'[data-case="{pair["id"]}"]').click()
        expect(page.locator("#casetitle")).to_contain_text(case["id"])
        for check in case["after"]["worlds"]:
            probe = check["id"]
            observed = pair["checks"][probe]
            row = page.locator(f'.matrix [data-probe="{probe}"]')
            row.click()
            expect(row).to_have_attribute("aria-pressed", "true")
            expect(row).to_have_class("testrow " + check["verdict"])
            expect(page.locator(".retailTrace td")).to_have_text(
                [
                    observed["values"][0].title(),
                    observed["result"].title(),
                    pair["orders"][0],
                    pair["orders"][observed["selected"]],
                ]
            )
            expect(page.locator(".inspectHead code")).to_have_text(probe)


def test_linked(page, url):
    """Click quickly so queued URL writes cannot hide a stale navigation entry."""
    page.goto("about:blank")
    page.goto(url + "#view=lab&pair=pair-06&test=base")
    page.set_viewport_size({"width": 1280, "height": 900})
    page.locator('.simSwitch [data-trial="other"]').click()
    page.locator("[data-lab-report]").press("Enter")
    target = re.compile(r"view=report&sample=retail&case=pair-06&probe=other$")
    expect(page).to_have_url(target)
    expect(page.locator("[data-return-lab]")).to_be_focused()
    expect(page.locator("#samples")).to_have_value("retail")
    expect(page.locator(".filter span")).to_have_text(["16", "12", "4"])
    expect(page.locator(".retailTrace td")).to_have_text(["已送达", "待处理", "order-11", "order-12"])
    expect(page.locator(".testrow[aria-pressed=true]")).to_contain_text("只改乙")
    page.go_back()
    expect(page).to_have_url(re.compile(r"view=lab&pair=pair-06&test=other$"))
    expect(page.locator(".simSwitch [data-trial][aria-pressed=true]")).to_have_attribute(
        "data-trial", "other"
    )
    page.go_forward()
    expect(page).to_have_url(target)
    page.locator("#lang").click()
    expect(page).to_have_url(re.compile(r"sample=retail&case=pair-06&probe=other&lang=en$"))
    page.reload()
    expect(page.locator(".testrow[aria-pressed=true]")).to_contain_text("Edit Bo")

    report = _export(page)
    validate_report(report)
    if report != page.evaluate("JSON.parse(document.querySelector('#data').textContent).study.retail"):
        raise AssertionError("Export did not preserve the complete linked report")
    _check_pairs(page, report)

    page.set_viewport_size({"width": 320, "height": 840})
    if page.evaluate("document.documentElement.scrollWidth > innerWidth"):
        raise AssertionError("Retail report overflows on a narrow screen")
    page.locator("#case-menu").click()
    page.locator('[data-filter="pass"]').click()
    expect(page.locator(".caseItem")).to_have_count(4)
    page.locator('[data-case="pair-13"]').click()
    page.locator('[data-probe="own"]').click()
    page.locator("[data-return-lab]").click()
    expect(page).to_have_url(re.compile(r"view=lab&pair=pair-13&test=own&lang=en$"))
    expect(page.locator(".simTitle")).to_contain_text("pair-13")
    expect(page.locator(".simSwitch [data-trial][aria-pressed=true]")).to_have_attribute(
        "data-trial", "own"
    )
    page.go_back()
    expect(page).to_have_url(re.compile(r"sample=retail&case=pair-13&probe=own&lang=en$"))
    expect(page.locator(".testrow[aria-pressed=true]")).to_contain_text("Edit Ava")

    # A manually imported copy must never inherit the bundled sample's annotations.
    local = {**report, "after": "local-copy"}
    page.locator("#openFile").click()
    page.locator("#reportfile").set_input_files(
        {"name": "copy.json", "mimeType": "application/json", "buffer": json.dumps(local).encode()}
    )
    expect(page.locator("#closeFile")).to_be_visible()
    expect(page.locator(".retailTrace, [data-return-lab], #samples")).to_have_count(0)
    page.locator('.tabs [data-view="lab"]').click()
    expect(page.locator(".labFileNote")).to_be_visible()
    page.locator("[data-lab-report]").click()
    expect(page.locator("[data-resume-file]")).to_be_visible()
    page.go_back()
    expect(page.locator(".labFileNote")).to_be_visible()
    page.go_forward()
    page.locator("[data-resume-file]").click()
    expect(page.locator("#closeFile")).to_be_visible()
    expect(page.locator(".genericversion code")).to_have_text("local-copy")
    if _export(page) != local:
        raise AssertionError("Returning to the imported report changed its contents")
    page.locator("#closeFile").click()
    expect(page.locator("#casetitle")).to_contain_text("pair-13")
    expect(page.locator(".testrow[aria-pressed=true]")).to_contain_text("Edit Ava")
    page.locator('.tabs [data-view="lab"]').click()
    expect(page.locator(".simTitle")).to_contain_text("pair-13")
    page.locator('.tabs [data-view="report"]').click()
    expect(page.locator("#samples")).to_have_value("orders")
    expect(page.locator(".intro")).to_contain_text("O17")
    page.goto("about:blank")

"""Check navigation between studies, a saved test, a report and its MCP review."""

import json
import re

from playwright.sync_api import expect
from query_browser import ROOT, URL, _check_json, _import, _round_trip, _run_test

from rowprobekit import QueryExample
from rowprobekit.query import pickup_fixture


def test_study_links(page, tmp, failures, folder, inspect, widths):
    def visit(hashcode):
        page.goto("about:blank")
        page.goto(URL + hashcode)

    def layout(name):
        for width in widths:
            inspect(page, name, width, failures, folder, capture=False)
        page.set_viewport_size({"width": 1440, "height": 940})

    visit("#view=study")
    source = json.loads((ROOT / "experiments/omissions/results.json").read_bytes())[
        "rowprobekit_two_passes"
    ]
    for method in ("first", "filter"):
        page.locator(f"[data-take={method}]").click()
        for order in ("front", "back"):
            page.locator(f"[data-place={order}]").click()
            result = source[f"{method}_target_{order}"]
            expect(page.locator(".fieldLegend b")).to_have_text(
                [str(result[key]) for key in ("normal", "added", "undetected")]
            )
    # Gray-code order visits every peer subset with one toggle at a time.
    for mask in (7, 6, 4, 5, 1, 0, 2, 3):
        for bit in range(3):
            b = page.locator(f'[data-peer="{bit + 1}"]')
            expected = bool(mask & (1 << bit))
            if (b.get_attribute("aria-pressed") == "true") != expected:
                b.click()
        expect(page.locator("#peerStudy .fieldResult .fieldLine").last).to_contain_text(
            "正确返回" if mask & 1 else "误拒"
        )
    expect(page).to_have_url(re.compile(r"peers=3"))
    page.reload()
    expect(page.locator('[data-peer="3"]')).to_have_attribute("aria-pressed", "false")
    for language in ("zh", "en"):
        page.locator(".fieldCard summary").first.click()
        page.locator(".fieldCard summary").last.click()
        layout("study-details-" + language)
        page.locator("#lang").click()

    page.locator("[data-study-demo=peer]").click()
    expect(page.locator("#qPresence")).to_have_attribute("aria-checked", "true")
    expect(page.locator("[data-method=companion]")).to_have_attribute("aria-pressed", "true")
    page.go_back()
    page.locator("[data-study-demo=account]").click()
    expect(page.locator("#qAbsent")).to_have_attribute("aria-checked", "true")
    expect(page.locator(".qSource")).to_contain_text("换账号")
    expect(page.locator(".qMarks .value")).to_contain_text("不符")
    expect(page.locator(".qMarks .source")).to_contain_text("不符")
    page.set_viewport_size({"width": 390, "height": 844})
    quick = page.locator(".qFast")
    expect(quick).to_contain_text("换账号")
    expect(page.locator(".queryLab h1")).to_contain_text("查无此单")
    quick.press("Enter")
    expect(page.locator(".qConclusion")).to_be_focused()
    expect(page.locator(".qConclusion")).to_be_in_viewport()
    page.locator('.qActions [data-open="run"]').click()
    page.locator('[data-command="2"]').click()
    expect(page.locator("#cmdText")).to_have_text(
        "python3 -B run.py explain rowprobe-sqlite/report.json --lang zh"
    )
    page.locator('[data-command="3"]').click()
    expect(page.locator("#cmdText")).to_contain_text("--no-match --rotate --out rowprobe-orders")
    page.keyboard.press("Escape")
    page.set_viewport_size({"width": 1440, "height": 940})
    plan = {**pickup_fixture(), "omit": ["account"]}
    example = QueryExample(plan, method="first", no_match=True)
    _run_test(page, tmp, example, example.compare())
    page.locator("[data-query-report]").click()
    expect(page.locator('[data-probe="absent-02"].testrow')).to_have_attribute("aria-pressed", "true")
    page.reload()
    page.locator("[data-return-query]").first.click()
    page.locator("[data-method=filter]").click()
    expect(page.locator(".qMarks .value")).to_contain_text("符合")
    expect(page.locator(".qMarks .source")).to_contain_text("不符")
    page.locator("[data-method=exact]").click()
    expect(page.locator(".qMarks .source")).to_contain_text("符合")
    page.locator("#qPresence").click()
    _check_json(
        page, "#queryJson", QueryExample(plan, method="exact", no_match=True, presence=True).compare()
    )
    for language in ("zh", "en"):
        layout("missing-" + language)
        page.locator("#lang").click()

    visit("#view=builder&mode=keys&fixture=same_before&omit=account")
    page.locator("#keyAbsent").press("Enter")
    expect(page.locator(".qSource")).to_contain_text("换账号")
    page.locator("#qAbsent").click()
    expect(page.locator(".qMarks .source")).to_contain_text("符合")
    visit("#view=builder&mode=sqlite")
    for method, name in (("filter", "filter"), ("exact", "control"), ("late", "late")):
        page.locator(f"[data-method={method}]").click()
        page.locator(f"[data-pickup-review={name}]").click()
        expect(page.locator(f"[data-rv-pickup={name}]")).to_have_attribute("aria-pressed", "true")
        page.locator('[data-open="run"]').click()
        expect(page.locator("#cmdText")).to_contain_text("--build " + name)
        page.locator('[data-command="1"]').click()
        expect(page.locator("#cmdText")).to_have_text(
            f"python3 -B run.py explain pickup-{name}/review.json --lang zh"
        )
        page.keyboard.press("Escape")
        page.locator("[data-return-sqlite]").click()
        expect(page.locator(f"[data-method={method}]")).to_have_attribute("aria-pressed", "true")
    page.locator(".keyModes [data-design=keys]").click()
    _import(page, json.dumps(plan).encode())
    page.locator(".tabs [data-view=release]").click()
    page.locator("[data-rv-pickup=filter_no_text]").click()
    page.locator("[data-return-sqlite]").click()
    expect(page.locator("#keyResume")).to_be_visible()
    page.locator("#keyResume").click()
    expect(page.locator("[data-pickup-review]")).to_have_count(0)
    page.locator(".keyModes [data-design=keys]").click()
    _round_trip(page, plan, "fixture.keys.json")
    page.locator("#keyForget").click()
    visit("#view=release&pickup=control")
    page.locator('[data-rv="open"]').click()
    document = json.loads((ROOT / "site/pickup-reviews.json").read_bytes())["control"]
    page.locator("#rvFile").set_input_files(
        {"name": "review.json", "mimeType": "application/json", "buffer": json.dumps(document).encode()}
    )
    expect(page.locator('[data-rv="reset"]')).to_be_visible()
    page.locator(".tabs [data-view=builder]").click()
    page.locator(".keyModes [data-design=sqlite]").click()
    expect(page.locator("[data-pickup-review]")).to_have_count(0)
    page.locator(".tabs [data-view=release]").click()
    expect(page.locator('[data-rv="reset"]')).to_be_visible()
    page.goto("about:blank")

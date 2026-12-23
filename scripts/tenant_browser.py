"""Keep the public three-order trace aligned with measured data and away from local files."""

import json
import re

from playwright.sync_api import expect
from query_browser import ROOT, URL, _check_json
from tenant_pages import tenant_pages


def test_tenants(page, failures, folder, inspect, widths):
    page.set_viewport_size({"width": 1440, "height": 940})
    page.goto("about:blank")
    page.goto(URL + "#view=study")
    page.locator("[data-tenant-report]").press("Enter")
    key = "tenant-first"
    report = page.locator(".tenantTrace")
    expect(page.locator("#samples")).to_have_value(key)
    expect(page.locator("#detail")).to_be_focused()
    expect(page).to_have_url(re.compile(r"sample=tenant-first&case=order-02&probe=base"))
    expect(report.locator(".outside strong")).to_have_text(["B · E/X1", "A · E/X1"])
    page.go_back()
    expect(page.locator("[data-tenant-report]")).to_be_visible()
    page.go_forward()
    page.locator('[data-probe="other-02"]').click()
    expect(page.locator("#casetitle")).to_contain_text("回复却是 B")
    for method in ("exact", "filter", "first"):
        page.locator(f'[data-variant="tenant-{method}"]').click()
        expect(page.locator('[data-case="order-02"]')).to_have_attribute("aria-current", "true")
        expect(page.locator('[data-probe="other-02"]')).to_have_attribute("aria-pressed", "true")
    page.locator('[data-probe="base"]').click()
    catalog, traces = tenant_pages(ROOT / "examples")
    for lang in ("zh", "en"):
        for width in widths:
            inspect(page, "tenant-" + lang, width, failures, folder)
        page.set_viewport_size({"width": 320, "height": 810})
        page.locator("#case-menu").click()
        page.locator(".tenantSide .reproduce summary").click()
        inspect(page, "tenant-menu-" + lang, 320, failures, folder, capture=False)
        page.locator('[data-case="order-01"]').click()
        expect(report.locator(".inside strong")).to_have_text("A · E/X1")
        page.set_viewport_size({"width": 1440, "height": 940})
        for mode in catalog:
            page.locator(f'[data-variant="{mode}"]').click()
            expect(page.locator(".tenantSide pre")).to_contain_text("--method " + mode.split("-")[1])
            if lang == "zh":
                _check_json(page, "#export", catalog[mode])
            actual = page.evaluate("""() => {
              const choices=['A · E/X1','B · E/X1','B · W/X2'];
              const lookup={Open:'open',Closed:'closed',Refused:'denied',处理中:'open',已关闭:'closed',拒绝:'denied'};
              const all={};
              const click=(attr,id)=>document.querySelector('[data-'+attr+'="'+id+'"]').click();
              for(const {dataset:{case:order}} of document.querySelectorAll('[data-case]')){
                click('case',order);
                const current=all[order]={};
                for(const {dataset:{probe}} of document.querySelectorAll('.testrow[data-probe]')){
                  click('probe',probe);
                  const trace=document.querySelector('.tenantTrace');
                  const [expected,actual]=[...trace.querySelectorAll('.tenantAnswers b')].map(b=>lookup[b.innerText]);
                  const selected=[...trace.querySelectorAll('li')].flatMap(li=>{
                    const label=li.querySelector('b').textContent;
                    if(!['Wrong row','Target hit','Extra row','误取此行','已取目标','额外取回'].includes(label))return [];
                    return [choices.indexOf(li.querySelector('strong').textContent)];
                  }).sort();
                  current[probe]=[expected,actual,selected];
                }
              }
              return all;
            }""")
            expected = {
                order: {
                    probe: [traces["reference"][order][probe][0], *mark] for probe, mark in cells.items()
                }
                for order, cells in traces[mode].items()
            }
            if actual != expected:
                raise AssertionError(
                    f"The displayed orders diverged from the public SQLite fixture: {mode} {lang}"
                )
        page.locator('[data-variant="tenant-first"]').click()
        page.locator('[data-case="order-02"]').click()
        page.locator("#lang").click()

    # The same report loaded as a file only has counts and labels. Never attach fixture values to it.
    page.locator("#openFile").click()
    page.locator("#reportfile").set_input_files(
        {"name": "report.json", "mimeType": "application/json", "buffer": json.dumps(catalog[key]).encode()}
    )
    expect(page.locator("#closeFile")).to_be_visible()
    expect(report).to_have_count(0)
    expect(page.locator(".tenantSide")).to_have_count(0)
    page.locator("#closeFile").click()
    expect(report).to_be_visible()
    page.locator("#samples").select_option("orders")
    expect(report).to_have_count(0)
    page.goto("about:blank")

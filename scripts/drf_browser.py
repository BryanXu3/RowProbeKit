"""Exercise the local API workbench offline against the independently checked evidence."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.drf_orders.audit import checked  # noqa: E402

WIDTHS = (1440, 1040, 901, 830, 740, 626, 625, 390, 320)
ROUTE = "#view=shop&page=reads&surface=api"
STAGES = ("json", "field", "combined")


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def choose(page, key, value):
    button = page.locator(f'[data-os="{key}"][data-val="{value}"]')
    if button.get_attribute("aria-pressed") != "true":
        button.press("Enter")
        expect(button).to_be_focused()
    expect(button).to_have_attribute("aria-pressed", "true")


def layout(page, context):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 880})
        issue = page.evaluate("""() => {
          if(document.documentElement.scrollWidth > innerWidth+1) return "viewport";
          const items = document.querySelectorAll(
            '.drfStudy,.drfStudy :is(button,h2,h3,p,select,summary,table,th,td,dd,details,.osPanel,.drfFinding),'+
            '.drfRoute,.drfRoute button,.osIntro h1'
          );
          for (const el of items) {
            if (!el.clientWidth) continue;
            const box = el.getBoundingClientRect();
            if (box.left < -2 || box.right > innerWidth+2 || el.scrollWidth>el.clientWidth+2)
              return [el.tagName,el.className,el.scrollWidth-el.clientWidth,el.innerText.slice(0,30)];
          }
        }""")
        require(not issue, (context, width, issue))
    page.set_viewport_size({"width": WIDTHS[0], "height": 980})


def gate(page, control, row, stage):
    selected = row["checks"][stage]
    for key in ("requests", "cells"):
        expect(page.locator(f'[data-drf-count="{key}"] td')).to_have_text(
            [str(selected[key][k]) for k in ("pass", "fail", "review")]
        )
    status = (
        "miss"
        if selected["rebound"]["pass"] or control == "extra_read"
        else "fail"
        if selected["cells"]["fail"]
        else "review"
        if selected["cells"]["review"]
        else "pass"
    )
    expect(page.locator(".drfFinding." + status)).to_be_visible()
    values = []
    for name in STAGES:
        result = row["checks"][name]
        values.append(
            f"{result['rebound']['fail']} / {row['rebound']}"
            if row["rebound"]
            else f"{result['cells']['pass']} / {row['cells']}"
        )
    expect(page.locator(".drfChecks strong")).to_have_text(values)


def evidence(page, endpoint, control, row, cost):
    expect(page.locator(".drfCost dd")).to_have_text(
        [
            str(row["sql"]["pairs"]),
            f"{row['sql']['plain_selects']} → {row['sql']['observed_selects']}",
            f"{row['loaded_models']} / {row['extra_models']}",
            str(row["recorded_prices"]),
        ]
    )
    rewrite = control in ("after_render", "tagged_swap", "tag_loss", "tag_identity")
    timing = cost["rewrite"] if rewrite else cost["endpoints"][endpoint]
    expect(page.locator(".drfTime b")).to_have_text(f"{timing['median_paired_delta_ns'] / 1e6:+.2f} ms")
    page.locator(".drfCost summary").click()
    samples = page.locator(".drfCost details tbody tr")
    expect(samples).to_have_count(6)
    for i, (a, b) in enumerate(timing["samples_ns"]):
        expect(samples.nth(i).locator("td")).to_have_text(
            [f"{a / 1e6:.2f}", f"{b / 1e6:.2f}", f"{(b - a) / 1e6:+.2f}"]
        )
    page.locator(".drfEnd summary").click()
    for name, values in (
        ("after_render", ["0", "0", "12"]),
        ("tagged_swap", ["12", "0", "0"]),
        ("tag_loss", ["0", "12", "0"]),
    ):
        expect(page.locator(f'[data-drf-late="{name}"] td')).to_have_text(values)
    for arm, value in (("native", "926 / 926"), ("equal_swap", "12 / 12"), ("different_swap", "360 / 360")):
        expect(page.locator(f'[data-drf-pair="{arm}"] td')).to_have_text([value, value])


def export(page, endpoint, control, row):
    name = f"drf-{endpoint}-{control}.json"
    with page.expect_download() as pending:
        page.locator('[data-os="saveApi"]').click()
    download = pending.value
    require(download.suggested_filename == name, "Unrecognized filename")
    actual = json.loads(download.path().read_bytes())
    require(actual == {"endpoint": endpoint, "control": control, "result": row}, "Wrong API export")
    download.delete()
    page.locator(".drfActions [data-open=run]").click()
    dialog = page.locator("#run")
    expect(dialog).to_be_visible()
    expect(dialog.locator("#cmdText")).to_contain_text(
        "pip install -r integrations/drf_orders/requirements.txt"
    )
    command = f"python -IB integrations/drf_orders/run.py --case {endpoint} {control}"
    for index, expected in enumerate(
        (
            command,
            command + " --verify " + name,
            "python -ISB integrations/drf_orders/audit.py --check",
            "python -IB integrations/drf_orders/run.py --check",
            "python -IB integrations/drf_orders/benchmark.py",
        ),
        1,
    ):
        dialog.locator(f'[data-command="{index}"]').click()
        expect(dialog.locator("#cmdText")).to_have_text(expected)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def navigation(page, base, suffix, endpoints):
    normal = base + "&endpoint=list&control=equal_swap&check=combined"
    page.goto(base + "&endpoint=__proto__&control=constructor&check=bad&lang=" + ("en" if suffix else "zh"))
    expect(page).to_have_url(normal + suffix)
    choose(page, "control", "after_render")
    selected = base + "&endpoint=list&control=after_render&check=combined"
    expect(page).to_have_url(selected + suffix)
    page.reload()
    expect(page.locator(".drfStudy")).to_have_attribute("data-drf", "after_render")
    page.locator("#lang").click()
    expect(page).to_have_url(selected + ("" if suffix else "&lang=en"))
    page.locator("#lang").click()
    choose(page, "endpoint", "detail")
    expect(page).to_have_url(base + "&endpoint=detail&control=equal_swap&check=combined" + suffix)
    page.go_back()
    expect(page).to_have_url(selected + suffix)
    page.set_viewport_size({"width": 320, "height": 780})
    for endpoint, cases in endpoints.items():
        choose(page, "endpoint", endpoint)
        for key, row in cases.items():
            page.locator("#drfSelect").select_option(key)
            expect(page.locator("#drfSelect")).to_have_value(key)
            gate(page, key, row, "combined")
    page.locator(".drfEnd summary").click()
    page.locator('[data-os="inspectApi"][data-val="tagged_swap"]').click()
    expect(page).to_have_url(base + "&endpoint=list&control=tagged_swap&check=combined" + suffix)
    expect(page.locator("#drfSelect")).to_have_value("tagged_swap")
    expect(page.locator(".drfChecks [aria-pressed=true]")).to_be_focused()
    page.evaluate("""() => {
      const original=URL.createObjectURL;
      try {
        URL.createObjectURL=()=>{throw Error("offline")};
        document.querySelector('[data-os="saveApi"]').click();
      } finally {URL.createObjectURL=original}
    }""")
    expect(page.locator("#drfExport")).to_contain_text("unavailable" if suffix else "无法导出")
    page.locator(".drfTransfer > a").click()
    expect(page.locator(".srcGrid")).to_be_visible()
    choose(page, "surface", "api")
    expect(page).to_have_url(normal + suffix)
    page.set_viewport_size({"width": WIDTHS[0], "height": 980})


def run(page, site):
    archive = checked()
    endpoints = archive["results"]["endpoints"]
    base = (site / "index.html").as_uri() + ROUTE
    for lang in ("zh", "en"):
        suffix = "&lang=en" if lang == "en" else ""
        page.goto(base + "&lang=" + lang)
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN" if lang == "zh" else "en")
        for endpoint, cases in endpoints.items():
            choose(page, "endpoint", endpoint)
            expect(page.locator('[data-os="control"]')).to_have_count(len(cases))
            for key, row in cases.items():
                choose(page, "control", key)
                for stage in STAGES:
                    choose(page, "check", stage)
                    gate(page, key, row, stage)
                expect(page).to_have_url(
                    base + f"&endpoint={endpoint}&control={key}&check=combined" + suffix
                )
                evidence(page, endpoint, key, row, archive["cost"])
                layout(page, (lang, endpoint, key))
                if key in ("native", "tagged_swap", "tag_loss", "extra_read"):
                    export(page, endpoint, key, row)
        navigation(page, base, suffix, endpoints)
        page.locator(".osRelated .osLink").click()
        expect(page).to_have_url((site / "project-docs/index.html").as_uri() + "#orders-s18")
        heading = page.locator("#orders-s18")
        expect(heading).to_have_text("接口金额来自哪一单")
        expect(heading).to_be_in_viewport()
        page.locator('#orders a[href*="control=tagged_swap"]').click()
        expect(page).to_have_url(base + "&endpoint=list&control=tagged_swap&check=combined")
        gate(page, "tagged_swap", endpoints["list"]["tagged_swap"], "combined")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT)
    parser.add_argument("--browser", choices=("chrome", "webkit"), default="chrome")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome") if args.browser == "chrome" else pw.webkit.launch()
        try:
            context = browser.new_context(
                offline=True, reduced_motion="reduce", viewport={"width": WIDTHS[0], "height": 980}
            )
            page = context.new_page()
            page.set_default_timeout(5000)
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on(
                "request",
                lambda req: (
                    errors.append("external request") if req.url.startswith(("http:", "https:")) else None
                ),
            )
            run(page, args.site.resolve())
        finally:
            browser.close()
    require(not errors, errors)
    print(
        f"{args.browser} passed 17 controls, three checks, two languages and {len(WIDTHS)} widths offline."
    )


if __name__ == "__main__":
    main()

"""Test the offline allocation replay against the independently checked fixture."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.odoo_allocations.audit import CASES, PRICES, checked, receipt, same  # noqa: E402

WIDTHS = (1440, 1200, 1091, 1090, 1024, 956, 955, 800, 796, 795, 675, 516, 515, 390, 376, 375, 360, 320)


def layout(page, where):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        issue = page.evaluate("""async () => {
          await document.fonts.ready;
          if (document.documentElement.scrollWidth > innerWidth + 1) return "viewport";
          for (const el of document.querySelectorAll("header *,main *,footer *")) {
            const box = el.getBoundingClientRect();
            if (!box.width || !el.clientWidth) continue;
            if (box.left < -1 || box.right > innerWidth + 1 || el.scrollWidth > el.clientWidth + 2)
              return ["clipped",el.tagName,el.className,el.innerText.slice(0,42),el.clientWidth,el.scrollWidth];
            if (el.matches("button,p,td,th,summary,.segment") && parseFloat(getComputedStyle(el).fontSize)<11)
              return ["type",el.tagName,el.innerText.slice(0,60)];
          }
        }""")
        if issue:
            raise AssertionError((where, width, issue))
    page.set_viewport_size({"width": 1440, "height": 920})


def money(cents):
    return f"${cents / 100:.2f}"


def bars(rows, lang):
    buckets = {}
    for row in rows:
        source = row["source"]
        buckets[source] = buckets.get(source, 0) + row["amount"]
    return [
        [alias or ("未知" if lang == "zh" else "Unbound"), money(buckets[alias])]
        for alias in ("A", "B", None, "C")
        if alias in buckets
    ]


def check_case(page, data, case, price, lang, stage):
    example = receipt(data, case, price)
    item = example["before"] if stage == "before" else example
    got = page.evaluate("""() => {
      const all = selector => Array.from(document.querySelectorAll(selector));
      return {
        title:document.querySelector('h1 span').innerText,
        verdict:document.querySelector('#decision').dataset.verdict,
        checks:all(".checks [data-status]").map(el=>el.dataset.status),
        totals:all(".barLabel strong").map(el=>el.innerText),
        bars:all(".bar").map(bar=>Array.from(bar.children,el=>[el.firstElementChild.innerText,el.lastElementChild.innerText])),
        prices:all(".quote tbody tr").map(row=>row.lastElementChild.innerText),
        output:all(".export tbody tr").map(row=>row.lastElementChild.innerText),
        probe:all(".probe tbody tr").map(row=>row.lastElementChild.innerText)
      };
    }""")
    totals, columns = [], []
    for center in ("North", "South"):
        plan = [row for row in example["expected"] if row["target"] == center]
        observed = [row for row in item["outputs"] if row["target"] == center]
        parts = [part for row in observed for part in row["parts"]]
        totals.extend([money(sum(row["amount"] for row in group)) for group in (plan, observed)])
        columns.extend([bars(plan, lang), bars(parts, lang)])
    expected = {
        "title": money(example["quote"]["total"]),
        "verdict": item["report"]["verdict"],
        "checks": [item["checks"][key] for key in ("centers", "membership", "sources")]
        + [item["report"]["verdict"]],
        "totals": totals,
        "bars": columns,
        "prices": [money(row["total"]) for row in example["quote"]["lines"]],
        "output": [money(row["amount"]) for row in item["outputs"]],
        "probe": [money(data["prices"][p]["cases"]["swap"]["outputs"][0]["amount"]) for p in PRICES],
    }
    same(got, expected, f"rendered {lang}, {case}, {price}, {stage}")


def download(page, item):
    with page.expect_download() as pending:
        page.locator("#download").click()
    file = pending.value
    same(file.suggested_filename, "allocation-example.json", "download name")
    same(json.loads(file.path().read_bytes()), item, "download contents")
    file.delete()


def choose(page, key, value):
    button = page.locator(f'[data-key="{key}"][data-choice="{value}"]')
    if button.get_attribute("aria-pressed") != "true":
        button.press("Enter")
        expect(button).to_be_focused()
        expect(button).to_have_attribute("aria-pressed", "true")


def exercise(page, site):
    data = checked()
    url = (site / "integrations/odoo_allocations/index.html").as_uri()
    home = (site / "index.html").as_uri()
    count = 0
    for lang in ("en", "zh"):
        page.goto(home + f"#view=lab&lang={lang}")
        expect(page.locator(".allocShortcut")).to_be_visible()
        page.locator(".allocShortcut").click()
        expect(page).to_have_url(url + f"#lang={lang}&case=swap")
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN" if lang == "zh" else "en")
        page.locator("#sales").click()
        expect(page.locator(".lines tr.fail td:nth-child(3)")).to_have_text("Q02-3")
        page.locator("#allocations").click()
        expect(page).to_have_url(url + f"#lang={lang}&case=swap")
        choose(page, "case", "missing")
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "review")
        page.go_back()
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "fail")
        page.go_forward()
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "review")
        page.locator("#detail summary").click()
        for case in CASES:
            choose(page, "case", case)
            for price in PRICES:
                choose(page, "price", price)
                for stage in ("before", "final") if case == "late" else ("final",):
                    if case == "late":
                        choose(page, "stage", stage)
                    check_case(page, data, case, price, lang, stage)
                    count += 1
            layout(page, (lang, case))
            download(page, receipt(data, case, price))
        page.set_viewport_size({"width": 320, "height": 800})
        choose(page, "stage", "before")
        page.locator("#language").click()
        page.reload()
        expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
        expect(page.locator('[data-key="stage"][aria-pressed=true]')).to_have_attribute(
            "data-choice", "before"
        )
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "pass")
        page.locator("#home").click()
        expect(page.locator(".salesShortcut")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 920})
    page.goto(url + "#case=__proto__&price=invalid&stage=before&lang=x")
    expect(page.locator('[data-key="case"][aria-pressed=true]')).to_have_attribute("data-choice", "swap")
    expect(page.locator('[data-key="price"][aria-pressed=true]')).to_have_attribute("data-choice", "1250")
    expect(page.locator('[data-key="stage"]')).to_have_count(0)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chrome", "chromium", "webkit"), default="chrome")
    parser.add_argument("--site", type=Path, default=ROOT)
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = (
            pw.chromium.launch(channel="chrome")
            if args.browser == "chrome"
            else getattr(pw, args.browser).launch()
        )
        try:
            page = browser.new_page(offline=True, viewport={"width": 1440, "height": 920})
            page.set_default_timeout(6500)
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.on(
                "request",
                lambda req: errors.append(req.url) if req.url.startswith(("http:", "https:")) else None,
            )
            count = exercise(page, args.site.resolve())
        finally:
            browser.close()
    if errors:
        raise AssertionError(errors)
    print(
        f"{args.browser} passed {count} views, two languages, 12 downloads, history and {len(WIDTHS)} widths."
    )


if __name__ == "__main__":
    main()

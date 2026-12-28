"""Check the offline Oscar amount view against the two independently validated local reports."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrations.oscar_page.amounts.verify import validate

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "integrations/oscar_page/amounts"
WIDTHS = (1440, 981, 810, 390, 320)
ROUTE = "#view=shop&page=reads&surface=amounts"
COMMAND = "python -IB integrations/oscar_page/amounts/"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def choose(page, key, value):
    button = page.locator(f'[data-os="{key}"][data-val="{value}"]')
    if button.get_attribute("aria-pressed") != "true":
        button.click()
        expect(button).to_be_focused()
    expect(page.locator(f'[data-os="{key}"][aria-pressed=true]')).to_have_attribute("data-val", str(value))


def layout(page, case):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 900})
        issue = page.evaluate("""() => {
          if (document.documentElement.scrollWidth > innerWidth + 1) return "viewport";
          const scopes = ".srcGrid,.srcLedger,.srcSlots,.srcChecks,.osSurfaces";
          for (const node of document.querySelectorAll(scopes)) {
            for (const el of [node, ...node.querySelectorAll(
              'button,h2,summary,li,dd,td,th,table,.srcDiagram,.sourceBox,.srcOutcome'
            )]) {
              if (!el.clientWidth) continue;
              const b=el.getBoundingClientRect();
              if (b.left < -2 || b.right > innerWidth+2 || el.scrollWidth > el.clientWidth+2)
                return [el.tagName, el.className, el.scrollWidth-el.clientWidth];
            }
          }
        }""")
        check(not issue, (case, width, issue))


def commands(page, row, zh):
    page.locator('.srcGrid [data-open="run"]').click()
    dialog = page.locator("#run")
    expect(dialog).to_be_visible()
    cases = (f"run.py --case {row['page']} {row['mode']}", "run.py --check", "ledger_study.py --check")
    for index, command in enumerate(cases, 1):
        choice = dialog.locator(f'[data-command="{index}"]')
        choice.click()
        expect(choice).to_be_focused()
        expect(dialog.locator("#cmdText")).to_have_text(COMMAND + command)
        if index == 1:
            code = {"pass": 0, "fail": 1, "unknown": 3}[row["verdict"]]
            expect(dialog.locator("#runBody p")).to_contain_text(
                f"预期退出 {code}" if zh else f"Expect exit {code}"
            )
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()


def sources(page, row, zh):
    sheet, mode = row["page"], row["mode"]
    state = row["verdict"]
    verdict = {
        "pass": ("Matched", "核对通过"),
        "fail": ("Mismatch", "发现偏差"),
        "unknown": ("Unknown", "证据不足"),
    }
    word = verdict[state][zh]
    expect(page.locator(".srcGrid")).to_have_attribute("data-observation", state)
    expect(page.locator(".srcOutcome." + state + " b")).to_have_text(word)
    expect(page.locator(".srcStats dd")).to_have_text(
        [str(row["rows"]), *(str(row["counts"].get(k, 0)) for k in ("pass", "fail", "unknown"))]
    )
    visible = row["visible_match"]
    expect(page.locator(".srcChecks [data-visible]")).to_have_attribute(
        "data-visible", str(visible).lower()
    )
    expect(page.locator(".srcChecks dd")).to_have_text(
        [
            (("Differs", "不一致"), ("Matches", "一致"))[visible][zh],
            word,
            f"{row['plain_selects']} → {row['observed_selects']}",
        ]
    )
    if not page.locator(".srcSlots[open]").count():
        page.locator(".srcSlots summary").click()
    slots = page.locator(".srcSlots li")
    expect(slots.first).to_be_visible()
    origins = row["source_slots"]
    actual = slots.evaluate_all("els => els.map(el => el.dataset.sourceSlot)")
    check(actual == [str(x or "") for x in origins], (sheet, mode, "source slots"))

    def order(slot):
        return f"R{20 * (sheet - 1) + slot:03}" if slot else ("待核实" if zh else "Unknown")

    def total(slot):
        return "£57.00" if sheet == 1 and slot == 3 else "£42.00"

    labels = [order(3 - i if mode == "reorder" and i <= 2 else i) for i in range(1, len(origins) + 1)]
    expect(slots.locator("b")).to_have_text([order(x) for x in origins])
    expect(slots.locator("span")).to_have_text(
        [(f"第 {i} 行" if zh else f"Row {i}") + " · " + name for i, name in enumerate(labels, 1)]
    )
    n = 3 if mode == "different" else 2
    expected = origins[:n]
    boxes = page.locator(".srcFlows [data-slot]")
    expect(boxes.locator("span")).to_have_text(labels[:n])
    expect(boxes.locator("b")).to_have_text([total(x or i) for i, x in enumerate(expected, 1)])
    expect(boxes.locator("small")).to_have_text(
        [("金额来自 " if zh else "Source ") + order(x) for x in expected]
    )
    expect(page.locator(".srcFlows .left span")).to_have_text([order(i) for i in range(1, n + 1)])
    expect(page.locator(".srcFlows .left b")).to_have_text([total(i) for i in range(1, n + 1)])
    lines = page.locator(".srcFlows path").evaluate_all("els => els.map(el => el.getAttribute('class'))")
    check(
        lines
        == ["unknown" if x is None else "pass" if x == i else "fail" for i, x in enumerate(expected, 1)],
        (sheet, mode, "diagram"),
    )


def ledger(page, aggregate):
    expect(page.locator(".srcLedger")).to_be_visible()
    expect(page.locator(".srcLedger tbody tr")).to_have_count(3)
    for name, arm in aggregate["arms"].items():
        sql = arm["sql"]
        expect(page.locator(f'.srcLedger [data-amount-arm="{name}"] td')).to_have_text(
            [
                f"{arm['pages_matching_ledger']} / {arm['pages']}",
                str(arm["expected_rows"]),
                str(arm["confirmed_swapped_cells"]),
                f"{sql['plain_selects']:,} → {sql['observed_selects']:,}",
            ]
        )


def run(page, site):
    synthetic, aggregate = (
        json.loads((EVIDENCE / name).read_bytes()) for name in ("results.json", "aggregate.json")
    )
    validate(synthetic, aggregate)
    url = (site / "index.html").as_uri() + ROUTE
    for lang in ("zh", "en"):
        zh = lang == "zh"
        suffix = "" if zh else "&lang=en"
        page.goto(url + "&sheet=2&binding=exchange&lang=" + lang)
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN" if zh else "en")
        expect(page.locator(".srcGrid")).to_have_attribute("data-observation", "fail")
        expect(page.locator('[data-os="binding"][aria-pressed=true]')).to_have_attribute(
            "data-val", "exchange"
        )
        for row in synthetic["rows"]:
            sheet, mode = row["page"], row["mode"]
            choose(page, "sheet", sheet)
            expect(page.locator('[data-os="binding"]')).to_have_count(8 if sheet == 1 else 7)
            if sheet == 2 and mode == "native":
                expect(page.locator('[data-os="binding"][aria-pressed=true]')).to_have_attribute(
                    "data-val", "exchange"
                )
            choose(page, "binding", mode)
            sources(page, row, zh)
            ledger(page, aggregate)
            layout(page, (lang, sheet, mode))
            commands(page, row, zh)
            expect(page).to_have_url(url + f"&sheet={sheet}&binding={mode}" + suffix)
        page.reload()
        expect(page.locator(".srcGrid")).to_have_attribute("data-observation", "unknown")
        expect(page.locator('[data-os="binding"][aria-pressed=true]')).to_have_attribute(
            "data-val", "missing_receipt"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, default=ROOT)
    parser.add_argument("--browser", choices=("chrome", "webkit"), default="chrome")
    args = parser.parse_args()
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome") if args.browser == "chrome" else pw.webkit.launch()
        try:
            context = browser.new_context(offline=True, reduced_motion="reduce")
            page = context.new_page()
            page.set_default_timeout(4500)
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
    check(not errors, errors)
    print(f"{args.browser} passed 15 amount controls in both languages at {len(WIDTHS)} widths offline.")


if __name__ == "__main__":
    main()

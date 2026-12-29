"""Check the offline Oscar amount view against the independently validated local reports."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from integrations.oscar_page.amounts.coverage_audit import validate as validate_coverage
from integrations.oscar_page.amounts.verify import validate

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "integrations/oscar_page/amounts"
WIDTHS = (1440, 1360, 981, 871, 810, 390, 320)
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
          const scopes = ".srcGrid,.srcLedger,.srcSlots,.srcChecks,.osSurfaces,.srcRoute,.covStudy";
          for (const node of document.querySelectorAll(scopes)) {
            for (const el of [node, ...node.querySelectorAll(
              'button,h2,summary,li,dd,td,th,table,.covChart b,.covChart span,.srcDiagram,.sourceBox,.srcOutcome,.srcFlag,.srcRecord,.srcReason'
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
        [
            ("金额来自 " if zh else "Source ") + order(x)
            if x
            else ("来源待核实" if zh else "Source unknown")
            for x in expected
        ]
    )
    expect(page.locator(".srcFlows .left span")).to_have_text([order(i) for i in range(1, n + 1)])
    expect(page.locator(".srcFlows .left b")).to_have_text([total(i) for i in range(1, n + 1)])
    lines = page.locator(".srcFlows path").evaluate_all("els => els.map(el => el.getAttribute('class'))")
    check(
        lines
        == ["unknown" if x is None else "pass" if x == i else "fail" for i, x in enumerate(expected, 1)],
        (sheet, mode, "diagram"),
    )


def inspect_rows(page, row, zh):
    """Compare every selectable row with the fixture, including rows outside the initial diagram."""
    sheet, mode = row["page"], row["mode"]
    slots = row["source_slots"]
    expect(page.locator(".srcRecord code")).to_have_text("source_slots = " + json.dumps(slots))

    def order(slot):
        return f"R{20 * (sheet - 1) + slot:03}"

    def price(slot):
        return "£57.00" if sheet == 1 and slot == 3 else "£42.00"

    for slot, source in enumerate(slots, 1):
        actual = page.locator(".srcInspection").evaluate("""node => {
          const pressed = document.querySelector(".srcFlows [aria-pressed=true]");
          return {
            row: node.dataset.row, issue: node.dataset.issue,
            selected: pressed.dataset.slot, origin: pressed.dataset.origin,
            orders: [...node.querySelectorAll("td code")].map(el => el.textContent),
            prices: [...node.querySelectorAll("td span")].map(el => el.textContent),
            marks: [...node.querySelectorAll(".srcFlag")].map(el => el.textContent),
            highlighted: document.querySelector(".srcFlows .left[data-active=true] span")?.textContent ?? null
          };
        }""")
        moved = mode == "reorder" and slot <= 2
        changed = mode == "different" and slot == 1
        label = 3 - slot if moved else slot
        screen = ("Matches", "显示一致")
        if moved:
            screen = ("Moved", "顺序不符")
        elif changed:
            screen = ("Wrong total", "金额不符")
        if source is None:
            origin = ("Unknown", "证据不足")
        elif source == label:
            origin = ("Same order", "同一订单")
        else:
            origin = ("Wrong order", "取错订单")
        expected = {
            "row": str(slot),
            "issue": "bound" if slot == source else next(iter(row["issues"])),
            "selected": str(slot),
            "origin": str(source or ""),
            "orders": [order(label), order(slot)] + ([order(source)] if source else []),
            "prices": [price(3 if changed else slot), price(slot)] + ([price(source)] if source else []),
            "marks": [screen[zh], origin[zh]],
            "highlighted": order(source) if source else None,
        }
        check(actual == expected, (sheet, mode, slot, expected, actual))
        page.locator('.srcPager [data-step="1"]').click()
    expect(page.locator(".srcInspection")).to_have_attribute("data-row", "1")
    expect(page.locator('.srcPager [data-step="1"]')).to_be_focused()


def row_links(page, url, zh):
    """Deep links, browser history and input bounds use the same page-relative row."""
    suffix = "" if zh else "&lang=en"
    second = url + "&sheet=2&binding=exchange&row=2"
    page.goto(second + ("&lang=zh" if zh else suffix))
    detail = page.locator(".srcInspection")
    expect(detail).to_have_attribute("data-row", "2")
    expect(detail.locator("td code")).to_have_text(["R022", "R022", "R021"])
    expect(page).to_have_url(second + suffix)
    page.reload()
    expect(detail).to_have_attribute("data-row", "2")
    page.locator("#lang").click()
    expect(page).to_have_url(second + ("&lang=en" if zh else ""))
    expect(detail).to_have_attribute("data-row", "2")
    page.locator("#lang").click()
    choose(page, "binding", "reorder")
    expect(detail.locator("td code")).to_have_text(["R021", "R022", "R021"])
    expect(detail).to_have_attribute("data-issue", "row_order")
    moved = second.replace("exchange", "reorder") + suffix
    expect(page).to_have_url(moved)
    choose(page, "surface", "fields")
    expect(detail).to_have_count(0)
    page.go_back()
    expect(page).to_have_url(moved)
    expect(detail).to_have_attribute("data-row", "2")
    choose(page, "binding", "missing_event")
    expect(detail).to_have_attribute("data-issue", "bound")
    previous = page.locator('.srcPager [data-step="-1"]')
    previous.press("Enter")
    expect(previous).to_be_focused()
    expect(detail).to_have_attribute("data-issue", "event_count")
    previous.click()
    expect(detail).to_have_attribute("data-issue", "bound")
    first = page.locator('.srcFlows [data-slot="1"]')
    first.click()
    expect(first).to_be_focused()
    expect(detail).to_have_attribute("data-issue", "event_count")
    expect(page).to_have_url(url + "&sheet=2&binding=missing_event" + suffix)
    page.locator('.srcFlows [data-slot="2"]').press("Enter")
    expect(detail).to_have_attribute("data-issue", "bound")
    choose(page, "binding", "missing_receipt")
    expect(detail).to_have_attribute("data-issue", "receipt")
    choose(page, "sheet", "1")
    expect(detail).to_have_attribute("data-row", "2")
    page.locator(".srcSlots summary").click()
    page.locator(".srcSlots button").last.click()
    expect(detail).to_be_focused()
    expect(detail).to_have_attribute("data-row", "20")
    expect(page).to_have_url(url + "&sheet=1&binding=missing_receipt&row=20" + suffix)
    choose(page, "sheet", "2")
    expect(detail).to_have_attribute("data-row", "1")
    expect(page).to_have_url(url + "&sheet=2&binding=missing_receipt" + suffix)
    for invalid in ("0", "3", "-1", "1.5", "02", "2e0", "%3Cbad%3E"):
        base = url + "&sheet=2&binding=exchange"
        page.goto(base + "&row=" + invalid + suffix)
        expect(detail).to_have_attribute("data-row", "1")
        expect(page).to_have_url(base + suffix)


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


def coverage(page, url, zh, report):
    suffix = "" if zh else "&lang=en"
    route = url + "&study=coverage"
    choose(page, "study", "coverage")
    expect(page).to_have_url(route + suffix)
    for model, study in report["models"].items():
        choose(page, "model", model)
        for loss in ("none", "one"):
            choose(page, "loss", loss)
            curve = study["best_after_loss" if loss == "one" else "best"]
            expect(page.locator(".covChart b")).to_have_text(list(map(str, curve)))
            for scope, plan in study["plans"].items():
                choose(page, "scope", scope)
                score = plan["robust" if loss == "one" else "detected"]
                for name, count in (("score", score), ("best", curve[plan["rows"]])):
                    expect(page.locator(f"[data-coverage-{name}]")).to_have_text(
                        f"{count} / {study['variants']}"
                    )
                expect(page.locator(".covChart [data-picked=true] span")).to_have_text(str(plan["rows"]))
                watched = {"first": "A", "group": "AC", "all": "ABCD"}[scope]
                for pattern, wrong in (("single", "CD"), ("both", "ABCD"), ("borrow", "D")):
                    if pattern == "borrow" and model != "reuse":
                        continue
                    choose(page, "pattern", pattern)
                    lost = next((k for k in watched if k in wrong), watched[0]) if loss == "one" else None
                    states = [
                        "skipped"
                        if k not in watched
                        else "lost"
                        if k == lost
                        else "wrong"
                        if k in wrong
                        else "ok"
                        for k in "ABCD"
                    ]
                    actual = page.locator(".covExample tbody tr").evaluate_all(
                        "els=>els.map(e=>e.dataset.evidence)"
                    )
                    check(actual == states, (model, loss, scope, pattern, actual))
                    expect(page.locator(".covExample .srcOutcome")).to_have_class(
                        "srcOutcome " + ("fail" if "wrong" in states else "unknown")
                    )
                layout(page, (model, loss, scope))
    link = route + "&model=reuse&loss=one&scope=all" + suffix
    expect(page).to_have_url(link)
    page.reload()
    expect(page.locator(".covExample [data-evidence=lost] th")).to_have_text("D £20")
    both = page.locator('[data-os="pattern"][data-val="both"]')
    both.press("Enter")
    expect(both).to_be_focused()
    detail = route + "&model=reuse&loss=one&scope=all&pattern=both"
    expect(page).to_have_url(detail + suffix)
    page.locator("#lang").click()
    expect(page).to_have_url(detail + ("&lang=en" if zh else ""))
    page.locator("#lang").click()
    choose(page, "study", "rows")
    page.go_back()
    expect(page).to_have_url(detail + suffix)
    expect(page.locator(".covExample [data-evidence=wrong]")).to_have_count(3)
    page.locator(".covMethod [data-open=run]").click()
    for index, script in enumerate(("coverage_audit", "coverage_study"), 1):
        page.locator(f"#run [data-command='{index}']").click()
        base = COMMAND.replace("-IB", "-ISB") if index == 1 else COMMAND
        expect(page.locator("#cmdText")).to_have_text(base + script + ".py --check")
    page.keyboard.press("Escape")
    page.goto(route + "&model=invalid&loss=bad&scope=__proto__&pattern=borrow" + suffix)
    expect(page).to_have_url(route + suffix)
    expect(page.locator('[data-os="pattern"][aria-pressed=true]')).to_have_attribute("data-val", "single")


def run(page, site):
    synthetic, aggregate = (
        json.loads((EVIDENCE / name).read_bytes()) for name in ("results.json", "aggregate.json")
    )
    validate(synthetic, aggregate)
    report = json.loads((EVIDENCE / "coverage.json").read_bytes())
    validate_coverage(report)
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
            inspect_rows(page, row, zh)
            commands(page, row, zh)
            expect(page).to_have_url(url + f"&sheet={sheet}&binding={mode}" + suffix)
        page.reload()
        expect(page.locator(".srcGrid")).to_have_attribute("data-observation", "unknown")
        expect(page.locator('[data-os="binding"][aria-pressed=true]')).to_have_attribute(
            "data-val", "missing_receipt"
        )
        row_links(page, url, zh)
        coverage(page, url, zh, report)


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
    print(
        f"{args.browser} passed 15 controls at {len(WIDTHS)} widths, "
        "plus all amount rows, 30 coverage conditions and deep links in both languages offline."
    )


if __name__ == "__main__":
    main()

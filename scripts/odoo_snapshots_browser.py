"""Validate the bilingual quotation viewer, archived decisions and both offline downloads."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.odoo_snapshots.audit import (  # noqa: E402
    CASES,
    MASKS,
    POLICIES,
    checked,
    inputs,
    same,
    verify,
)

WIDTHS = (
    1440,
    1200,
    1111,
    1110,
    1024,
    921,
    920,
    820,
    768,
    701,
    700,
    610,
    591,
    590,
    461,
    460,
    390,
    376,
    375,
    360,
    320,
)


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
              return ["clipped",el.tagName,el.className,el.innerText.slice(0,48),el.clientWidth,el.scrollWidth];
            if (el.matches("button,p,td,th,summary") && parseFloat(getComputedStyle(el).fontSize)<11)
              return ["type",el.tagName,el.innerText.slice(0,60)];
            if (el.matches(".terms strong") && box.height > parseFloat(getComputedStyle(el).lineHeight)*1.5)
              return ["wrapped price",el.innerText];
          }
        }""")
        if issue:
            raise AssertionError((where, width, issue))
    page.set_viewport_size({"width": 1440, "height": 920})


def money(cents):
    return f"${cents / 100:.2f}"


def check(page, data, lang, case, policy, mask):
    item = data["cases"][case]
    report = item["reports"][policy][mask]
    actual = page.evaluate("""() => {
      const all = sel => Array.from(document.querySelectorAll(sel));
      const one = sel => document.querySelector(sel);
      return {
        case:one("[data-case][aria-pressed=true]").dataset.case,
        policy:one("[data-policy][aria-pressed=true]").dataset.policy,
        hidden:all("button[data-source][aria-pressed=false]").map(el=>el.dataset.source).join("") || "none",
        verdict:one("#decision").dataset.verdict,
        reason:one("#reason").textContent,
        units:one("#count").innerText,
        rows:all(".delivered").map(el=>Number(el.dataset.edition)),
        highlight:all(".matrix tbody tr").map(el=>Array.from(el.querySelectorAll(".terms"),t=>t.classList.contains("chosen"))),
        terms:all(".terms strong").map(el=>el.innerText),
        shares:all(".shares tbody tr").map(el=>Array.from(el.querySelectorAll("td"),td=>td.innerText)),
        totals:all(".shares tfoot td").map(el=>el.innerText),
        eligible:parseInt(one("#eligible").innerText),
        lang:document.documentElement.lang
      };
    }""")
    editions = [-1 if src in mask else int(v) for src, v in zip("ABC", CASES[case][0], strict=True)]
    facts = [d["facts"][s] for s in "ABC" for d in data["policies"][policy]]
    shares = [[row["parts"][i]["amount"] for row in item["outputs"]] for i in range(3)]
    totals = [row["amount"] for row in item["outputs"]]
    label = f"{item['units']} 件" if lang == "zh" else f"{item['units']} units"
    expected = {
        "case": case,
        "policy": policy,
        "hidden": mask,
        "verdict": report["verdict"],
        "reason": report["reason"],
        "units": label if mask == "none" else "未知" if lang == "zh" else "Unknown",
        "rows": editions,
        "highlight": [[i == 0, i == 1] for i in editions],
        "terms": [f"{f['quantity']} × {money(f['unit_cents'])}" for f in facts],
        "shares": [[money(a), money(b), money(a + b)] for a, b in shares],
        "totals": [money(x) for x in totals + [sum(totals)]],
        "eligible": len(report["eligible"]),
        "lang": "zh-CN" if lang == "zh" else "en",
    }
    if actual != expected:
        changes = {k: [actual[k], v] for k, v in expected.items() if actual[k] != v}
        raise AssertionError((lang, case, policy, mask, changes))


def downloads(page, data, case, policy, mask):
    files = []
    for key in ("policy", "writer"):
        with page.expect_download() as pending:
            page.locator("#" + key).click()
        download = pending.value
        same(download.suggested_filename, key + ".json", "download filename")
        files.append(json.loads(download.path().read_bytes()))
        download.delete()
    same(files, inputs(data, case, policy, mask), "download pair")
    same(verify(data, files)[1], data["cases"][case]["reports"][policy][mask], "audited download")


def keypress(page, selector):
    control = page.locator(selector)
    control.press("Enter")
    expect(control).to_be_focused()


def exercise(page, site):
    data = checked()
    url = (site / "integrations/odoo_snapshots/index.html").as_uri()
    home = (site / "index.html").as_uri()
    count = 0
    for lang in ("en", "zh"):
        page.goto(home + f"#view=lab&lang={lang}")
        page.locator(".snapshotShortcut").click()
        expect(page).to_have_url(url + f"#lang={lang}&case=mixed")
        page.locator("#prior").click()
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "fail")
        page.locator("#snapshots").click()
        expect(page).to_have_url(url + f"#lang={lang}&case=mixed")
        page.locator("#details summary").click()
        keypress(page, "#toggle-A")
        check(page, data, lang, "mixed", "either", "A")
        page.go_back()
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "fail")
        page.go_forward()
        expect(page.locator("#decision")).to_have_attribute("data-verdict", "review")
        keypress(page, "#policy-edited")
        keypress(page, "#compare")
        check(page, data, lang, "retry", "edited", "none")
        keypress(page, "#case-return")
        check(page, data, lang, "return", "edited", "none")
        keypress(page, "#toggle-C")
        check(page, data, lang, "return", "edited", "C")
        for i, case in enumerate(CASES):
            for policy in POLICIES:
                for mask in MASKS:
                    page.goto(url + f"#lang={lang}&case={case}&policy={policy}&hide={mask}")
                    page.wait_for_function(
                        """([c,p,m]) => document.querySelector('[data-case][aria-pressed=true]')?.dataset.case===c &&
                        document.querySelector('[data-policy][aria-pressed=true]')?.dataset.policy===p &&
                        (Array.from(document.querySelectorAll('button[data-source][aria-pressed=false]'),
                         el=>el.dataset.source).join('') || 'none')===m""",
                        arg=[case, policy, mask],
                    )
                    if not page.locator("#details").evaluate("el => el.open"):
                        page.locator("#details summary").click()
                    check(page, data, lang, case, policy, mask)
                    count += 1
                    if mask == MASKS[i] and policy == POLICIES[i % 2]:
                        downloads(page, data, case, policy, mask)
                    if mask in ("ABC", "none") and policy == "edited":
                        layout(page, (lang, case, mask))
        page.set_viewport_size({"width": 320, "height": 790})
        keypress(page, "#language")
        page.reload()
        if not page.locator("#details").evaluate("el => el.open"):
            page.locator("#details summary").click()
        check(page, data, "en" if lang == "zh" else "zh", "restored", "edited", "ABC")
        page.locator("#sales").click()
        expect(page.locator(".lines tr.fail td:nth-child(3)")).to_have_text("Q02-3")
        page.go_back()
        page.locator("#home").click()
        expect(page.locator(".allocShortcut")).to_be_visible()
        page.set_viewport_size({"width": 1440, "height": 920})
    page.goto(url + "#case=__proto__&policy=constructor&hide=abc&lang=x")
    page.locator("#details summary").click()
    check(page, data, "en", "mixed", "either", "none")
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("chrome", "chromium", "webkit"), default="chromium")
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
        f"{args.browser} passed {count} views, {len(WIDTHS)} widths, 14 download pairs, links, focus and history."
    )


if __name__ == "__main__":
    main()

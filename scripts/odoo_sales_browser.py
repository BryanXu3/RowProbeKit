"""Verify the Odoo quotation replay against independently checked data in both languages."""

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from integrations.odoo_sales.audit import checked, receipt, same  # noqa: E402

WIDTHS = (1440, 1100, 1024, 960, 901, 861, 860, 740, 706, 705, 626, 520, 390, 360, 320)


def layout(page, context):
    for width in WIDTHS:
        page.set_viewport_size({"width": width, "height": 893})
        problem = page.evaluate("""async () => {
          await document.fonts.ready;
          if(document.documentElement.scrollWidth > innerWidth+1)return "viewport";
          for (const el of document.querySelectorAll("main *, header *, footer *")) {
            const box = el.getBoundingClientRect();
            if(!box.width || !el.clientWidth)continue;
            if (box.left < -1 || box.right > innerWidth+1 ||
               (el.tagName !== "SELECT" && el.scrollWidth > el.clientWidth+2)) {
              return ["clipped",el.tagName,el.className,el.innerText.slice(0,60),box.width,el.scrollWidth];
            }
            if(el.matches("button,p,td,th,small,code") && parseFloat(getComputedStyle(el).fontSize)<11)
              return ["type",el.tagName,el.innerText.slice(0,60)];
          }
        }""")
        if problem:
            raise AssertionError((context, width, problem))
    page.set_viewport_size({"width": 1440, "height": 920})


def download(page, expected):
    with page.expect_download() as result:
        page.locator("#download").click()
    file = result.value
    same(file.suggested_filename, "sales-cell.json", "filename")
    same(json.loads(file.path().read_bytes()), expected, "download")
    file.delete()


def check_cases(page, data):
    # Use the local controls, including both edit choices. Read the rendered DOM rather
    # than the bundled evidence object. The Python side supplies an independent oracle.
    samples = page.evaluate("""async () => {
      async function choose(key,value) {
        const button = document.querySelector('[data-key="'+key+'"][data-choice="'+value+'"]');
        if (button.getAttribute("aria-pressed") !== "true") {
          // Keep scripted history changes below WebKit's per-window navigation limit.
          await new Promise(resolve => setTimeout(resolve, 145));
          button.click();
        }
      }
      const get = selector => Array.from(document.querySelectorAll(selector), n => n.innerText);
      const seen = [];
      for(const method of ["native", "sum", "swap", "mix", "unequal"]){
        await choose("case", method);
        for(const mode of method==="native" ? ["kept"] : ["kept","scalar"]){
          if(method!=="native")await choose("mode",mode);
          for(const n of [1,2,3,4]){
            await choose("page",n);
            const keys=get(".rows strong");
            if(!keys.length){
              if(!document.querySelector(".empty") || document.querySelector("#download,.probe"))
                throw Error("Unexpected empty page");
              continue;
            }
            for(const key of keys){
              await choose("row",key);
              const slots = document.querySelector(".probeChoices") ? ["1","3"] : ["1"];
              for (const slot of slots) {
                if(slots.length===2)await choose("slot",slot);
                const source = get(".lines tbody td:nth-child(3)");
                const verdict = document.querySelector(".details .mark").classList[1];
                const probe = document.querySelector(".responses .mark")?.classList[1] || null;
                seen.push({method,mode,n,key,slot,verdict,probe,source,keys,amounts:get(".prices strong"),
                  counts:get(".legend strong"),changes:get(".responses tbody td:last-child")});
              }
            }
          }
        }
      }
      return seen;
    }""")
    same(len(samples), 9 * (11 + 6), "rendered cases")
    unknown = "Unknown" if page.locator("html").get_attribute("lang") == "en" else "未知"
    for item in samples:
        method, mode, key, slot = (item[k] for k in ("method", "mode", "key", "slot"))
        case = data["cases"][method]
        target = receipt(data, method, mode, key, slot)
        edit = target["edit"]
        same(item["keys"], data["pages"][item["n"] - 1], "visible page")
        same(item["verdict"], target["verdict"], "combined")
        same(item["source"], target["sources"] or [unknown] * 3, "rendered sources")
        same(item["amounts"], [f"${target[k] / 100:.2f}" for k in ("expected", "actual")], "amounts")
        same(item["counts"], [str(case["totals"][mode][s]) for s in ("pass", "fail", "review")], "all rows")
        same(item["probe"], edit["verdict"] if edit else None, "edited verdict")
        same(
            item["changes"],
            [f"${edit[k] / 100:.2f}" for k in ("own", "peer")] if edit else [],
            "edited prices",
        )


def run(page, url):
    result = checked()
    for lang in ("en", "zh"):
        page.goto(url + f"#lang={lang}&case=mix&mode=kept&row=Q01&slot=1")
        expect(page.locator("html")).to_have_attribute("lang", "zh-CN" if lang == "zh" else "en")
        expect(page.locator(".lines tr.fail td:nth-child(3)")).to_have_text("Q02-3")
        expect(page.locator(".responses .pass.mark")).to_have_count(1)
        button = page.locator('[data-key=slot][data-choice="3"]')
        button.press("Enter")
        expect(button).to_be_focused()
        expect(page.locator(".responses .fail.mark")).to_have_count(1)
        page.go_back()
        expect(page.locator(".responses .pass.mark")).to_have_count(1)
        page.go_forward()
        expect(page.locator(".responses .fail.mark")).to_have_count(1)
        layout(page, (lang, "mix"))
        download(page, receipt(result, "mix", "kept", "Q01", "3"))
        page.locator("[data-key=mode][data-choice=scalar]").click()
        layout(page, (lang, "scalar"))
        download(page, receipt(result, "mix", "scalar", "Q01", "3"))
        page.locator("[data-key=row][data-choice=Q03]").click()
        expect(page.locator(".unpaired")).to_be_visible()
        download(page, receipt(result, "mix", "scalar", "Q03", "3"))
        page.locator(".unpaired button").click()
        check_cases(page, result)
        layout(page, (lang, "empty"))
        page.set_viewport_size({"width": 320, "height": 740})
        page.locator(".empty button").click()
        page.locator("#small-case").select_option("swap")
        page.locator("[data-choice=kept]").click()
        page.locator("#jump").click()
        expect(page.locator(".probeChoices [aria-pressed=true]")).to_be_focused()
        page.locator("#language").click()
        expect(page.locator("html")).to_have_attribute("lang", "en" if lang == "zh" else "zh-CN")
        page.reload()
        expect(page.locator("#small-case")).to_have_value("swap")
        layout(page, (lang, "swap"))
    page.goto(url + "#case=__proto__&row=Q07&page=xx&slot=2&mode=bogus")
    expect(page.locator(".details h2")).to_contain_text("Q07")
    expect(page.locator(".methods [aria-pressed=true]")).to_have_attribute("data-choice", "swap")
    page.goto(url + "#case=native&row=Q09&mode=scalar")
    expect(page.locator(".details h2")).to_contain_text("Q09")
    expect(page.locator(".seg")).to_have_count(0)
    layout(page, "native")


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
            run(page, (args.site.resolve() / "integrations/odoo_sales/index.html").as_uri())
        finally:
            browser.close()
    if errors:
        raise AssertionError(errors)
    print(
        f"{args.browser} passed 306 row and edit views, two languages, six exports and {len(WIDTHS)} widths."
    )


if __name__ == "__main__":
    main()
